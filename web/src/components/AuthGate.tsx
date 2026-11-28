import { useEffect, useState, type ReactNode } from "react";

import {
  fetchSession,
  signOut,
  UNAUTHENTICATED_EVENT,
  type SessionInfo,
} from "../auth";

type Phase = "checking" | "app" | "login";

/**
 * Shows the app when the hub knows this browser (trusted LAN, a session, or authentication is not
 * enforced yet) and a sign-in screen otherwise, also when a session ends while the app is open.
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const [phase, setPhase] = useState<Phase>("checking");
  const [session, setSession] = useState<SessionInfo | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void fetchSession(controller.signal).then((info) => {
      if (controller.signal.aborted) return;
      setSession(info);
      setPhase(
        info !== null && info.enforced && !info.authenticated ? "login" : "app",
      );
    });
    const onUnauthenticated = () => setPhase("login");
    window.addEventListener(UNAUTHENTICATED_EVENT, onUnauthenticated);
    return () => {
      controller.abort();
      window.removeEventListener(UNAUTHENTICATED_EVENT, onUnauthenticated);
    };
  }, []);

  if (phase === "checking") return null;
  if (phase === "login") {
    return (
      <main className="auth-gate">
        <h1>HomeServer</h1>
        <p>
          This hub is private. Sign in with the owner's Google account to
          continue.
        </p>
        {session === null || session.can_sign_in ? (
          <a className="auth-gate__button" href="/auth/login">
            Sign in with Google
          </a>
        ) : (
          <p className="auth-gate__note">
            Sign-in is not set up on the hub yet.
          </p>
        )}
      </main>
    );
  }
  return (
    <>
      {children}
      {session?.via === "session" ? (
        <button
          type="button"
          className="auth-gate__signout"
          onClick={() => void signOut()}
        >
          Sign out
        </button>
      ) : null}
    </>
  );
}
