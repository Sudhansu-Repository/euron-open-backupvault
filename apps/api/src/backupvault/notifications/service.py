"""Notifications: webhook, Slack, Discord and email for failed backups, integrity problems,
capacity warnings and recovery-test results.

Producers call ``emit`` inside their own transaction (it only inserts rows), and the worker
calls ``deliver_pending``, so a slow or broken receiver can never hold up a backup. Targets
are sealed (a webhook URL is usually a secret). Webhook URLs go through the SSRF guard: a
URL aimed at the cloud metadata service or, in production, at a private address is refused.
"""

from __future__ import annotations

import asyncio
import json
import smtplib
import uuid
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.audit.service import record
from backupvault.core import metrics
from backupvault.core.aws import aws_client
from backupvault.core.config import Settings
from backupvault.core.container import Container
from backupvault.core.errors import ConflictError, UnprocessableError
from backupvault.core.net import HostRefusedError, vet_host
from backupvault.core.scope import ScopedRepository
from backupvault.notifications.models import NotificationChannel, NotificationEvent
from backupvault.notifications.schemas import ChannelCreate, ChannelOut, ChannelUpdate, EventOut
from backupvault.orgs.access import Member


class ChannelRepository(ScopedRepository[NotificationChannel]):
    model = NotificationChannel
    noun = "Notification channel"


def _ctx(channel_id: uuid.UUID) -> str:
    return f"notification_channel:{channel_id}"


def _summary(kind: str, target: str) -> str:
    if kind == "email":
        return target
    p = urlparse(target)
    return f"{p.scheme}://{p.hostname}{':' + str(p.port) if p.port else ''}/..."


def to_out(c: NotificationChannel) -> ChannelOut:
    return ChannelOut(
        id=c.id,
        org_id=c.org_id,
        name=c.name,
        kind=c.kind,
        summary=c.summary,
        events=c.events,
        enabled=c.enabled,
        last_status=c.last_status,
        last_detail=c.last_detail,
        last_sent_at=c.last_sent_at,
        created_at=c.created_at,
    )


async def list_out(session: AsyncSession, m: Member) -> list[ChannelOut]:
    rows = await ChannelRepository(session, m.scope).all(order_by=[NotificationChannel.name])
    return [to_out(c) for c in rows]


async def create(
    container: Container, session: AsyncSession, m: Member, body: ChannelCreate
) -> NotificationChannel:
    m.require("admin", "Adding a notification channel")
    repo = ChannelRepository(session, m.scope)
    if await repo.all(NotificationChannel.name == body.name):
        raise ConflictError("A channel with this name already exists", code="name_taken")
    if body.kind != "email":
        await vet_url(container.settings, body.target)
    c = NotificationChannel(
        id=uuid.uuid4(),
        name=body.name,
        kind=body.kind,
        events=body.events,
        enabled=body.enabled,
        summary=_summary(body.kind, body.target),
        target_sealed=b"",
        created_by=m.user_id,
    )
    c.target_sealed = await container.sealer.seal(body.target, _ctx(c.id))
    repo.add(c)
    record(
        session,
        m.actor,
        "notification.channel_created",
        target_type="channel",
        target_id=c.id,
        org_id=m.org_id,
        name=c.name,
        kind=c.kind,
    )
    await session.commit()
    return c


async def update(session: AsyncSession, m: Member, cid: uuid.UUID, body: ChannelUpdate) -> None:
    m.require("admin", "Editing a notification channel")
    c = await ChannelRepository(session, m.scope).require(cid)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(c, k, v)
    record(
        session,
        m.actor,
        "notification.channel_updated",
        target_type="channel",
        target_id=c.id,
        org_id=m.org_id,
        **changes,
    )
    await session.commit()


async def delete(session: AsyncSession, m: Member, cid: uuid.UUID) -> None:
    m.require("admin", "Removing a notification channel")
    repo = ChannelRepository(session, m.scope)
    c = await repo.require(cid)
    record(
        session,
        m.actor,
        "notification.channel_deleted",
        target_type="channel",
        target_id=c.id,
        org_id=m.org_id,
        name=c.name,
    )
    await repo.delete(c)
    await session.commit()


async def vet_url(settings: Settings, url: str) -> None:
    """Refuse a URL aimed somewhere a webhook has no business going."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise UnprocessableError("The URL is not valid", code="bad_url")
    if p.scheme != "https" and not settings.notify_allow_private:
        raise UnprocessableError("Webhook URLs must use https", code="https_required")
    try:
        await vet_host(
            p.hostname,
            p.port or (443 if p.scheme == "https" else 80),
            allow_private=settings.notify_allow_private,
        )
    except HostRefusedError as exc:
        raise UnprocessableError(exc.message, code=exc.code) from exc


def emit(
    session: AsyncSession, org_id: uuid.UUID, event: str, subject: str, payload: dict[str, Any]
) -> None:
    """Queue one notification event; ``deliver_pending`` fans it out to subscribed channels.
    The channel is resolved at delivery, so ``channel_id`` is null on the queued row."""
    session.add(
        NotificationEvent(
            org_id=org_id,
            channel_id=None,
            event=event,
            subject=subject[:300],
            payload=json.loads(json.dumps(payload, default=str)),
            status="pending",
            created_at=datetime.now(UTC),
        )
    )


async def _send(container: Container, c: NotificationChannel, ev: NotificationEvent) -> None:
    s = container.settings
    target = await container.sealer.open(c.target_sealed, _ctx(c.id))
    text = f"{ev.subject}\n" + "\n".join(
        f"{k}: {v}" for k, v in ev.payload.items() if v not in (None, "")
    )
    if c.kind == "email":
        await _email(s, container, [a for a in target.split(",") if a], ev.subject, text)
        return
    await vet_url(s, target)
    if c.kind == "slack":
        body: dict[str, Any] = {
            "text": f"*{ev.subject}*\n{text.split(chr(10), 1)[1] if chr(10) in text else ''}"
        }
    elif c.kind == "discord":
        body = {
            "content": f"**{ev.subject}**\n{text.split(chr(10), 1)[1] if chr(10) in text else ''}"[
                :1900
            ]
        }
    else:
        body = {
            "event": ev.event,
            "subject": ev.subject,
            "payload": ev.payload,
            "at": ev.created_at.isoformat(),
        }
    async with httpx.AsyncClient(timeout=s.notify_timeout_s, follow_redirects=False) as client:
        r = await client.post(target, json=body, headers={"x-backupvault-event": ev.event})
    if r.status_code >= 300:
        raise RuntimeError(f"the receiver answered {r.status_code}")


async def _email(s: Settings, container: Container, to: list[str], subject: str, body: str) -> None:
    if s.email_backend == "ses":
        client = aws_client(s, "ses")
        await asyncio.to_thread(
            client.send_email,
            Source=s.email_from,
            Destination={"ToAddresses": to},
            Message={"Subject": {"Data": subject}, "Body": {"Text": {"Data": body}}},
        )
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.email_from, ", ".join(to), subject
    msg.set_content(body)

    def send() -> None:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.notify_timeout_s) as smtp:
            smtp.send_message(msg)

    await asyncio.to_thread(send)


async def deliver_pending(container: Container, limit: int = 50) -> int:
    """Fan queued events out to every enabled channel subscribed to them."""
    sent = 0
    async with container.db.sessionmaker() as session:
        events = list(
            await session.scalars(
                select(NotificationEvent)
                .where(NotificationEvent.status == "pending")
                .order_by(NotificationEvent.id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        )
        for ev in events:
            channels = list(
                await session.scalars(
                    select(NotificationChannel).where(
                        NotificationChannel.org_id == ev.org_id,
                        NotificationChannel.enabled.is_(True),
                    )
                )
            )
            targets = [c for c in channels if ev.event in c.events]
            ev.status, ev.detail = "sent", f"{len(targets)} channel(s)"
            for c in targets:
                try:
                    await _send(container, c, ev)
                    c.last_status, c.last_detail = "sent", None
                    metrics.NOTIFICATIONS.labels(c.kind, "sent").inc()
                except Exception as exc:
                    c.last_status, c.last_detail = "failed", str(exc)[:300]
                    ev.detail = f"{c.name}: {exc}"[:300]
                    metrics.NOTIFICATIONS.labels(c.kind, "failed").inc()
                c.last_sent_at = datetime.now(UTC)
            sent += 1
        await session.commit()
    return sent


async def send_test(
    container: Container, session: AsyncSession, m: Member, cid: uuid.UUID
) -> ChannelOut:
    m.require("admin", "Testing a notification channel")
    c = await ChannelRepository(session, m.scope).require(cid)
    ev = NotificationEvent(
        org_id=m.org_id,
        channel_id=c.id,
        event="backup.failed",
        subject="BackupVault test notification",
        payload={"note": "This is a test. Nothing is wrong."},
        status="sent",
        created_at=datetime.now(UTC),
    )
    try:
        await _send(container, c, ev)
        c.last_status, c.last_detail = "sent", None
    except Exception as exc:
        c.last_status, c.last_detail = "failed", str(exc)[:300]
    c.last_sent_at = datetime.now(UTC)
    record(
        session,
        m.actor,
        "notification.channel_tested",
        target_type="channel",
        target_id=c.id,
        org_id=m.org_id,
        status=c.last_status,
    )
    await session.commit()
    return to_out(c)


async def recent(session: AsyncSession, m: Member, limit: int = 50) -> list[EventOut]:
    rows = await session.scalars(
        select(NotificationEvent)
        .where(NotificationEvent.org_id == m.org_id)
        .order_by(NotificationEvent.id.desc())
        .limit(limit)
    )
    return [
        EventOut(
            id=e.id,
            channel_id=e.channel_id,
            channel_name=None,
            event=e.event,
            subject=e.subject,
            status=e.status,
            detail=e.detail,
            created_at=e.created_at,
        )
        for e in rows
    ]
