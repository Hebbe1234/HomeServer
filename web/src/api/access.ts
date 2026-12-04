// Types mirror the hub's /auth/tokens and /auth/sessions routes (src/homeserver/api/auth.py).
// Only a signed-in browser session may call them; the hub never returns a secret or a hash.

export interface AccessToken {
  id: string;
  name: string;
  scope: string;
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
  active: boolean;
}

export interface AccessSession {
  ref: string;
  email: string | null;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  current: boolean;
}

export class AccessError extends Error {
  constructor(
    readonly kind: "signin" | "error",
    message: string,
  ) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  if (response.status === 401) {
    throw new AccessError("signin", "Sign in with Google to manage access");
  }
  if (!response.ok) {
    throw new AccessError("error", `the hub answered HTTP ${response.status}`);
  }
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
}

export async function fetchTokens(): Promise<AccessToken[]> {
  return (await call<{ tokens: AccessToken[] }>("/auth/tokens")).tokens;
}

export async function fetchSessions(): Promise<AccessSession[]> {
  return (await call<{ sessions: AccessSession[] }>("/auth/sessions")).sessions;
}

export function revokeToken(id: string): Promise<void> {
  return call<void>(`/auth/tokens/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

export function revokeSession(ref: string): Promise<void> {
  return call<void>(`/auth/sessions/${encodeURIComponent(ref)}`, {
    method: "DELETE",
  });
}

export interface FeedSettings {
  birthdays: boolean;
  goals: boolean;
  library: boolean;
  titles: boolean;
}

export const FEED_SCOPE = "feed:read";

export async function fetchFeedSettings(): Promise<FeedSettings> {
  return call<FeedSettings>("/auth/feed");
}

/** Make (or rotate) the calendar feed token. The secret is in the answer once and never again. */
export async function createFeedToken(): Promise<{ path: string }> {
  return call<{ path: string }>("/auth/feed-token", { method: "POST" });
}

export interface ExposureLevel {
  sensitivity: string;
  calls: number;
  spike: boolean;
}

export interface ExposureToken {
  token: string;
  levels: ExposureLevel[];
  spike: boolean;
}

export interface WeekExposure {
  week_start: string;
  tokens: ExposureToken[];
}

/** Reads per client and sensitivity this week (counts only, never arguments or results). */
export async function fetchExposure(): Promise<WeekExposure> {
  return call<WeekExposure>("/auth/exposure");
}
