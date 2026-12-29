/**
 * Sign-in plumbing. The hub answers 401 to anything it does not know once authentication is on.
 * Every same-origin request goes through one wrapped `fetch`, so no endpoint module has to care:
 * writes carry the CSRF header the hub requires for cookie sessions, and a 401 raises one event
 * that the AuthGate turns into the sign-in screen. A request that carries an admin token is left to
 * its caller: there a 401 is about the token, and an ended session shows on the other requests.
 */

export const UNAUTHENTICATED_EVENT = "hub-unauthenticated";
const CSRF_HEADER = "X-Requested-With";
const CSRF_VALUE = "homeserver";
const ADMIN_HEADER = "X-Admin-Token";
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export interface SessionInfo {
  authenticated: boolean;
  via: "lan" | "token" | "session" | null;
  user: string | null;
  can_sign_in: boolean;
  enforced: boolean;
}

function sameOrigin(input: RequestInfo | URL): boolean {
  const raw =
    typeof input === "string"
      ? input
      : input instanceof URL
        ? input.href
        : input.url;
  const url = new URL(raw, window.location.href);
  return url.origin === window.location.origin;
}

function pathOf(input: RequestInfo | URL): string {
  const raw =
    typeof input === "string"
      ? input
      : input instanceof URL
        ? input.href
        : input.url;
  return new URL(raw, window.location.href).pathname;
}

let installed = false;

export function installAuthFetch(): void {
  if (installed) return;
  installed = true;
  const original = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    if (!sameOrigin(input)) return original(input, init);
    const method = (
      init?.method ?? (input instanceof Request ? input.method : "GET")
    ).toUpperCase();
    const headers = new Headers(
      init?.headers ?? (input instanceof Request ? input.headers : undefined),
    );
    let options = init;
    if (!SAFE_METHODS.has(method)) {
      headers.set(CSRF_HEADER, CSRF_VALUE);
      options = { ...init, headers };
    }
    const response = await original(input, options);
    if (
      response.status === 401 &&
      !headers.has(ADMIN_HEADER) &&
      !pathOf(input).startsWith("/auth/")
    ) {
      window.dispatchEvent(new Event(UNAUTHENTICATED_EVENT));
    }
    return response;
  };
}

/** The hub's view of this browser; null when it cannot be told (an old hub, offline): the app then
 * just loads and the hub itself still refuses what it must. */
export async function fetchSession(
  signal?: AbortSignal,
): Promise<SessionInfo | null> {
  try {
    const response = await fetch("/auth/session", {
      ...(signal ? { signal } : {}),
    });
    if (!response.ok) return null;
    const body: unknown = await response.json();
    if (typeof body !== "object" || body === null || !("authenticated" in body))
      return null;
    return body as SessionInfo;
  } catch {
    return null;
  }
}

export async function signOut(): Promise<void> {
  await fetch("/auth/logout", { method: "POST" });
  window.location.assign("/");
}
