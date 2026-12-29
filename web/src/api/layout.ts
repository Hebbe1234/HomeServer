// Mirrors the hub's GET /ui/layout, PUT /admin/layout and POST /admin/layout/undo
// (src/homeserver/api/layout.py).

import type { LayoutDoc } from "../sections/layout";
import { AdminError, getAdminToken } from "./admin";

export interface HubLayout {
  /** null: nothing is saved. */
  version: number | null;
  /** null: nothing is saved, or what is saved cannot be read; the default applies. */
  doc: LayoutDoc | null;
  can_undo: boolean;
}

/** The hub refused a write because it has a newer arrangement (or nothing to undo). */
export class LayoutConflictError extends AdminError {
  constructor(message: string) {
    super("error", message);
  }
}

const TIMEOUT_MS = 15_000;

type Fields = Record<string, unknown>;

function isObject(value: unknown): value is Fields {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isPage(value: unknown): boolean {
  return (
    isObject(value) &&
    typeof value.id === "string" &&
    typeof value.label === "string" &&
    typeof value.button === "boolean" &&
    typeof value.custom === "boolean"
  );
}

function isPlacement(value: unknown): boolean {
  return (
    isObject(value) &&
    typeof value.section === "string" &&
    typeof value.always === "boolean" &&
    typeof value.placed === "boolean"
  );
}

/** The value as an arrangement, or null when it is not one. */
export function parseDoc(value: unknown): LayoutDoc | null {
  if (!isObject(value)) return null;
  const { pages, areas, known } = value;
  const good =
    Array.isArray(pages) &&
    pages.every(isPage) &&
    isObject(areas) &&
    Object.values(areas).every((list) => Array.isArray(list) && list.every(isPlacement)) &&
    Array.isArray(known) &&
    known.every((id) => typeof id === "string");
  return good ? (value as unknown as LayoutDoc) : null;
}

async function read(response: Response): Promise<HubLayout> {
  const body: unknown = await response.json();
  if (!isObject(body) || !(body.version === null || typeof body.version === "number")) {
    throw new Error("not a layout answer");
  }
  return { version: body.version, doc: parseDoc(body.doc), can_undo: body.can_undo === true };
}

function limit(signal?: AbortSignal): AbortSignal {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  return signal ? AbortSignal.any([signal, timeout]) : timeout;
}

export async function fetchLayout(signal?: AbortSignal): Promise<HubLayout> {
  const response = await fetch("/ui/layout", { signal: limit(signal) });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return read(response);
}

async function write(path: string, method: string, body: unknown): Promise<HubLayout> {
  const token = getAdminToken();
  if (!token) throw new AdminError("missing-token", "No admin token set");
  const response = await fetch(path, {
    method,
    headers: { "X-Admin-Token": token, "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: limit(),
  });
  if (response.ok) return read(response);
  if (response.status === 401) throw new AdminError("rejected-token", "The hub rejected the admin token");
  if (response.status === 404) throw new AdminError("disabled", "Admin is not enabled on the hub");
  let detail = `the hub answered HTTP ${response.status}`;
  try {
    const parsed = (await response.json()) as { detail?: unknown };
    if (typeof parsed.detail === "string") detail = parsed.detail;
  } catch {
    // keep the generic message
  }
  if (response.status === 409) throw new LayoutConflictError(detail);
  throw new AdminError("error", detail);
}

export function saveLayout(baseVersion: number | null, doc: LayoutDoc): Promise<HubLayout> {
  return write("/admin/layout", "PUT", { base_version: baseVersion, doc });
}

export function undoLayout(baseVersion: number): Promise<HubLayout> {
  return write("/admin/layout/undo", "POST", { base_version: baseVersion });
}
