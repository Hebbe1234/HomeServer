// Types mirror the hub's /admin routes (src/homeserver/api/admin.py).

export interface Idea {
  number: number;
  title: string;
  url: string;
  labels: string[];
  origin: "agent" | "owner";
  epic: boolean;
  needs_human: boolean;
  status: "inbox" | "breakdown" | "parked" | "ready";
  /** Read-only extras for the review card; always sent by the hub, optional so older fixtures still type-check. */
  created_at?: string | null;
  excerpt?: string;
  theme?: string | null;
}

export interface Child {
  number: number;
  title: string;
  url: string;
  state: string;
  pr_url: string | null;
}

export interface Children {
  epic: number;
  children: Child[];
  closed: number;
  total: number;
}

export interface ActionResult {
  number: number;
  action: string;
  labels: string[];
  state: string;
  board_synced: boolean;
}

export interface BulkResult {
  results: { number: number; ok: boolean; error: string | null; result: ActionResult | null }[];
  succeeded: number;
  failed: number;
}

export type IdeaAction = "auto-breakdown" | "approve" | "reject" | "park";

export type AdminErrorKind = "missing-token" | "rejected-token" | "disabled" | "error";

export class AdminError extends Error {
  constructor(
    readonly kind: AdminErrorKind,
    message: string,
  ) {
    super(message);
  }
}

const TOKEN_KEY = "homeserver.adminToken";
const TIMEOUT_MS = 20_000;

export function getAdminToken(): string | null {
  return localStorage.getItem(TOKEN_KEY) || null;
}

export function setAdminToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token.trim());
}

export function clearAdminToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

async function call<T>(path: string, method = "GET", body?: unknown, signal?: AbortSignal): Promise<T> {
  const token = getAdminToken();
  if (!token) throw new AdminError("missing-token", "No admin token set");
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const headers: Record<string, string> = { "X-Admin-Token": token };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(`/admin${path}`, {
    method,
    headers,
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  });
  if (response.status === 401) throw new AdminError("rejected-token", "The hub rejected the admin token");
  if (response.status === 404 && path !== "/undo") {
    throw new AdminError("disabled", "Admin is not enabled on the hub");
  }
  if (!response.ok) {
    let detail = `the hub answered HTTP ${response.status}`;
    try {
      const parsed = (await response.json()) as { detail?: unknown };
      if (typeof parsed.detail === "string") detail = parsed.detail;
    } catch {
      // keep the generic message
    }
    throw new AdminError("error", detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function fetchIdeas(signal?: AbortSignal): Promise<Idea[]> {
  return (await call<{ ideas: Idea[] }>("/ideas", "GET", undefined, signal)).ideas;
}

export function fetchChildren(number: number, signal?: AbortSignal): Promise<Children> {
  return call<Children>(`/ideas/${number}/children`, "GET", undefined, signal);
}

export async function fetchInboxCount(signal?: AbortSignal): Promise<number> {
  return (await call<{ count: number }>("/inbox/count", "GET", undefined, signal)).count;
}

export function runAction(
  number: number,
  action: IdeaAction,
  options: { enabled?: boolean; comment?: string } = {},
): Promise<ActionResult> {
  return call<ActionResult>(`/ideas/${number}/${action}`, "POST", options);
}

export function runBulk(
  numbers: number[],
  action: IdeaAction,
  options: { enabled?: boolean; comment?: string } = {},
): Promise<BulkResult> {
  return call<BulkResult>("/ideas/bulk", "POST", { numbers, action, ...options });
}

export function addIdea(input: { title: string; body?: string; auto_breakdown?: boolean }) {
  return call<{ number: number; url: string; labels: string[]; board_synced: boolean }>("/ideas", "POST", input);
}

export function editIdea(
  number: number,
  change: { title?: string; body?: string; epic?: boolean; needs_human?: boolean },
): Promise<ActionResult> {
  return call<ActionResult>(`/ideas/${number}`, "PATCH", change);
}

export function undoLast(): Promise<{ number: number; action: string; labels: string[]; board_synced: boolean }> {
  return call("/undo", "POST");
}

/** Approve always means approve plus auto-breakdown. `enabled` is forced on: a blind flip would switch it off. */
export async function approveAndBreakdown(number: number): Promise<void> {
  await runAction(number, "approve");
  await runAction(number, "auto-breakdown", { enabled: true });
}

/**
 * Reverse the owner's last decision: an approve was two audited steps (auto-breakdown, then approve), everything
 * else one. The hub pops "the last audit row", so each popped row is checked against `number`; on a mismatch it
 * stops (something else was decided in between) and says so.
 */
export async function undoDecision(action: IdeaAction, number: number): Promise<void> {
  const expected: string[] = action === "approve" ? ["auto-breakdown", "approve"] : [action];
  for (const want of expected) {
    const r = await undoLast();
    if (r.number !== number || r.action !== want) {
      throw new AdminError("error", `Undo did not match #${number}: it reversed ${r.action} on #${r.number}. Check the list.`);
    }
  }
}

export interface Task {
  number: number;
  title: string;
  url: string;
  labels: string[];
  needs_human: boolean;
  status: "queued" | "working" | "in_review";
  pr_url: string | null;
}

export async function fetchTasks(signal?: AbortSignal): Promise<Task[]> {
  return (await call<{ tasks: Task[] }>("/tasks", "GET", undefined, signal)).tasks;
}

export function addTask(input: { title: string; body?: string; needs_human?: boolean }) {
  return call<{ number: number; url: string; labels: string[]; board_synced: boolean }>("/tasks", "POST", input);
}

export function cancelTask(number: number): Promise<ActionResult> {
  return call<ActionResult>(`/tasks/${number}/cancel`, "POST");
}

/** Strike a taste-ledger row out of the stats (or bring it back). */
export function setTasteStruck(issue: number, struck: boolean): Promise<void> {
  return call<void>(`/taste/${issue}/${struck ? "strike" : "unstrike"}`, "POST");
}
