// Types mirror the hub's /admin routes (src/homeserver/api/admin.py).

export interface Idea {
  number: number;
  title: string;
  url: string;
  labels: string[];
  origin: "agent" | "owner" | "papercut";
  epic: boolean;
  needs_human: boolean;
  status: "inbox" | "breakdown" | "parked" | "ready";
  /** Read-only extras for the review card; always sent by the hub, optional so older fixtures still type-check. */
  created_at?: string | null;
  excerpt?: string;
  theme?: string | null;
  /** Filed from a papercut the owner logged; it is pending until they approve it. */
  papercut?: boolean;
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
  /** The audit row this action wrote; Undo names it so it can never reverse something else. */
  audit_id?: number;
}

export interface BulkResult {
  results: { number: number; ok: boolean; error: string | null; result: ActionResult | null }[];
  succeeded: number;
  failed: number;
}

export type IdeaAction = "auto-breakdown" | "approve" | "reject" | "park";

export type AdminErrorKind = "missing-token" | "rejected-token" | "disabled" | "error";

export class AdminError extends Error {
  /** An approve whose first step worked and second failed: `auditIds` are the rows that did happen. */
  partial = false;
  auditIds: number[] = [];
  /** The hub's HTTP status, when it answered with a refusal. */
  status?: number;
  /** The token a refused request used: a newer one is not to blame. */
  token?: string;

  constructor(
    readonly kind: AdminErrorKind,
    message: string,
  ) {
    super(message);
  }
}

export function rejected(token: string): AdminError {
  const error = new AdminError("rejected-token", "The hub rejected the admin token");
  error.token = token;
  return error;
}

export const ADMIN_TOKEN_KEY = "homeserver.adminToken";
const TIMEOUT_MS = 20_000;

export function getAdminToken(): string | null {
  return localStorage.getItem(ADMIN_TOKEN_KEY) || null;
}

const tokenListeners = new Set<() => void>();

/** Told after setAdminToken and clearAdminToken (not about other tabs: see sections/adminToken.ts). */
export function onAdminTokenChange(listener: () => void): () => void {
  tokenListeners.add(listener);
  return () => tokenListeners.delete(listener);
}

export function setAdminToken(token: string): void {
  localStorage.setItem(ADMIN_TOKEN_KEY, token.trim());
  tokenListeners.forEach((tell) => tell());
}

export function clearAdminToken(): void {
  localStorage.removeItem(ADMIN_TOKEN_KEY);
  tokenListeners.forEach((tell) => tell());
}

async function call<T>(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
  prefix = "/admin",
): Promise<T> {
  const token = getAdminToken();
  if (!token) throw new AdminError("missing-token", "No admin token set");
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const headers: Record<string, string> = { "X-Admin-Token": token };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(`${prefix}${path}`, {
    method,
    headers,
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  });
  if (response.status === 401) throw rejected(token);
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
    const error = new AdminError("error", detail);
    error.status = response.status;
    throw error;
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

export function undoLast(auditId?: number): Promise<{ number: number; action: string; labels: string[]; board_synced: boolean }> {
  return call("/undo", "POST", auditId === undefined ? undefined : { audit_id: auditId });
}

/**
 * Approve always means approve plus auto-breakdown. `enabled` is forced on: a blind flip would switch it off.
 * Returns the audit ids (approve, then auto-breakdown). If only the second step fails the error is `partial` and
 * carries the approve's audit id; retry with `priorIds` set to run just the breakdown step (a second approve row
 * would make Undo leave the idea approved).
 */
export async function approveAndBreakdown(number: number, priorIds?: number[]): Promise<number[]> {
  let ids = priorIds ?? [];
  if (priorIds === undefined) {
    const first = await runAction(number, "approve");
    ids = first.audit_id === undefined ? [] : [first.audit_id];
  }
  try {
    const second = await runAction(number, "auto-breakdown", { enabled: true });
    return second.audit_id === undefined ? ids : [...ids, second.audit_id];
  } catch (e) {
    if (e instanceof AdminError) {
      e.partial = true;
      e.auditIds = ids;
    }
    throw e;
  }
}

/** Reverse a decision by naming its audit rows, newest first; stops at the first refusal. */
export async function undoDecision(auditIds: number[]): Promise<void> {
  if (auditIds.length === 0) throw new AdminError("error", "Nothing to undo: the hub did not report which rows it wrote.");
  for (const id of [...auditIds].reverse()) await undoLast(id);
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

export interface TapTag {
  id: number;
  label: string;
  action: "log" | "ack" | "timer";
  ack_key: string | null;
  timer_minutes: number | null;
  enabled: boolean;
}

export async function fetchTapTags(signal?: AbortSignal): Promise<TapTag[]> {
  return (await call<{ tags: TapTag[] }>("/tap/tags", "GET", undefined, signal)).tags;
}

/** The token comes back once, in `path` (`/tap/<id>?t=<token>`); it is not stored anywhere else. */
export function createTapTag(input: {
  label: string;
  action: TapTag["action"];
  ack_key?: string;
  timer_minutes?: number;
}) {
  return call<{ tag: TapTag; token: string; path: string }>("/tap/tags", "POST", input);
}

export function setTapTagEnabled(id: number, enabled: boolean): Promise<TapTag> {
  return call<TapTag>(`/tap/tags/${id}/enabled`, "POST", { enabled });
}

export function rotateTapTag(id: number) {
  return call<{ id: number; token: string; path: string }>(`/tap/tags/${id}/rotate`, "POST");
}

/** Close an open needs-human issue from the Unblock desk (the hub guards and audits it). */
export function markUnblockDone(number: number): Promise<{ number: number; state: string; board_synced: boolean }> {
  return call(`/unblock/${number}/done`, "POST", undefined, undefined, "");
}
