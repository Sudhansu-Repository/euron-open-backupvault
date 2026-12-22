import {
  BanIcon,
  CheckCircle2Icon,
  CircleDashedIcon,
  ClockIcon,
  Loader2Icon,
  ShieldCheckIcon,
  ShieldQuestionIcon,
  TriangleAlertIcon,
  WifiOffIcon,
  XCircleIcon,
  type LucideIcon,
} from "lucide-react";

import { Chip } from "@/components/ui/chip";
import { cn } from "@/lib/cn";
import { ARTIFACT, CHECK, inMotion, LEVEL, look, RESTORE, RUN, SERVER, TEST, type Look } from "@/lib/status";

const ICON: Record<string, LucideIcon> = {
  succeeded: CheckCircle2Icon,
  verified: CheckCircle2Icon,
  ready: CheckCircle2Icon,
  ok: CheckCircle2Icon,
  passed: CheckCircle2Icon,
  failed: XCircleIcon,
  corrupt: XCircleIcon,
  missing: XCircleIcon,
  error: TriangleAlertIcon,
  partial: TriangleAlertIcon,
  offline: WifiOffIcon,
  pending: ClockIcon,
  cancelled: BanIcon,
  deleting: ClockIcon,
};

function StateChip({ label, tone, status, className }: Look & { status: string; className?: string }) {
  const moving = inMotion(status) && status === "running";
  const Icon = moving ? Loader2Icon : (ICON[status] ?? CircleDashedIcon);
  return (
    <Chip tone={tone} className={className} data-status={status}>
      <Icon className={cn(moving && "animate-spin")} aria-hidden />
      {label}
    </Chip>
  );
}

export const RunStatusChip = ({ status, className }: { status: string; className?: string }) => (
  <StateChip {...look(RUN, status)} status={status} className={className} />
);
export const ArtifactStatusChip = ({ status, className }: { status: string; className?: string }) => (
  <StateChip {...look(ARTIFACT, status)} status={status} className={className} />
);
export const ServerStatusChip = ({ status, className }: { status: string; className?: string }) => (
  <StateChip {...look(SERVER, status)} status={status} className={className} />
);
export const CheckChip = ({ status, className }: { status: string; className?: string }) => (
  <StateChip {...look(CHECK, status)} status={status} className={className} />
);
export const RestoreStatusChip = ({ status, className }: { status: string; className?: string }) => (
  <StateChip {...look(RESTORE, status)} status={status} className={className} />
);
export const TestStatusChip = ({ status, className }: { status: string; className?: string }) => (
  <StateChip {...look(TEST, status)} status={status} className={className} />
);

/** The readiness level, with the icon that matches how much to trust it. */
export function LevelChip({ level, className, short = false }: { level: string; className?: string; short?: boolean }) {
  const l = (LEVEL as Record<string, (typeof LEVEL)[keyof typeof LEVEL]>)[level];
  const Icon = level === "recoverable" ? ShieldCheckIcon : level === "unproven" ? ShieldQuestionIcon : level === "at_risk" ? TriangleAlertIcon : CircleDashedIcon;
  return (
    <Chip tone={l?.tone ?? "neutral"} className={className} data-level={level}>
      <Icon aria-hidden />
      {short ? (l?.short ?? level) : (l?.label ?? level)}
    </Chip>
  );
}
