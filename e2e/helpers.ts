import { type APIRequestContext, type Browser, type BrowserContext, expect, type Page, request } from "@playwright/test";

const BASE = process.env.WEB_URL || "http://localhost:6310";
export const PASSWORD = process.env.E2E_PASSWORD || process.env.BACKUPVAULT_DEMO_PASSWORD || "";
export const ADMIN = { email: "priya.raman@northwind.example", password: PASSWORD };
export const OPERATOR_EMAIL = "daniel.okafor@northwind.example";
export const VIEWER_EMAIL = "lena.fischer@northwind.example";
export const ORG_NAME = "Northwind Labs";
export const RUN = process.env.E2E_RUN || Date.now().toString(36).slice(-5);

export function watchConsole(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(e.message));
  return errors;
}

async function retrying(fn: () => Promise<import("@playwright/test").APIResponse>) {
  for (let i = 0; i < 10; i++) {
    const resp = await fn();
    if (resp.status() !== 429) return resp;
    await new Promise((r) => setTimeout(r, Number(resp.headers()["retry-after"] ?? "5") * 1000));
  }
  return fn();
}

/** A signed-in API context. A bearer header needs no CSRF token (cookies would). */
export async function apiAs(email: string, password = PASSWORD): Promise<APIRequestContext> {
  const anon = await request.newContext({ baseURL: BASE });
  const resp = await retrying(() => anon.post("/api/v1/auth/login", { data: { email, password } }));
  expect(resp.status(), await resp.text()).toBe(200);
  const token = (await resp.json()) as { session_token: string };
  return request.newContext({
    baseURL: BASE,
    extraHTTPHeaders: { authorization: `Bearer ${token.session_token}` },
  });
}

export async function call<T = unknown>(ctx: APIRequestContext, method: string, path: string, data?: unknown, expected?: number): Promise<T> {
  const resp = await retrying(() => ctx.fetch(path, { method, data }));
  if (expected) expect(resp.status(), `${method} ${path}: ${await resp.text()}`).toBe(expected);
  else expect(resp.status(), `${method} ${path}: ${await resp.text()}`).toBeLessThan(300);
  return (resp.status() === 204 ? null : await resp.json()) as T;
}

export async function signedInContext(browser: Browser, email: string): Promise<{ context: BrowserContext; page: Page }> {
  // Sign in with a context of its own, so the session cookie is this person's and not the
  // admin session every suite shares through the config's storage state.
  const anon = await request.newContext({ baseURL: BASE });
  const resp = await retrying(() => anon.post("/api/v1/auth/login", { data: { email, password: PASSWORD }, headers: { "x-bv-csrf": "1" } }));
  expect(resp.status(), await resp.text()).toBe(200);
  const state = await anon.storageState();
  await anon.dispose();
  const context = await browser.newContext({ storageState: state, baseURL: BASE });
  return { context, page: await context.newPage() };
}

export interface Job {
  id: string;
  name: string;
  kind: string;
}
export interface Run {
  id: string;
  job_id: string;
  job_name: string;
  status: string;
}
export interface Demo {
  orgId: string;
  jobs: Job[];
  job: (name: string) => Job;
  succeededRun: Run;
  failedRun: Run;
}

/** The seeded organization and its records, for the parameterised pages. */
export async function demo(api: APIRequestContext): Promise<Demo> {
  const orgs = await call<{ id: string; name: string }[]>(api, "GET", "/api/v1/orgs");
  const org = orgs.find((o) => o.name === ORG_NAME);
  expect(org, "run make demo first").toBeTruthy();
  const q = `org_id=${org!.id}`;
  const jobs = await call<Job[]>(api, "GET", `/api/v1/jobs?${q}`);
  const runs = await call<{ items: Run[] }>(api, "GET", `/api/v1/runs?${q}&limit=100`);
  return {
    orgId: org!.id,
    jobs,
    job: (name: string) => jobs.find((j) => j.name === name)!,
    succeededRun: runs.items.find((r) => r.status === "succeeded")!,
    failedRun: runs.items.find((r) => r.status === "failed")!,
  };
}

/** Wait until a run reaches a terminal status. */
export async function waitRun(api: APIRequestContext, id: string, timeoutMs = 300_000): Promise<Run> {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const r = await call<Run>(api, "GET", `/api/v1/runs/${id}`);
    if (["succeeded", "partial", "failed", "cancelled"].includes(r.status)) return r;
    if (Date.now() > deadline) return r;
    await new Promise((r2) => setTimeout(r2, 2_000));
  }
}