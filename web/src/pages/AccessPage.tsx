import { useEffect, useState } from "react";

import { formatAge } from "../age";
import {
  AccessError,
  fetchSessions,
  fetchTokens,
  revokeSession,
  revokeToken,
  type AccessSession,
  type AccessToken,
} from "../api/access";
import { BackLink } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

function when(iso: string | null, now: Date): string {
  return iso === null ? "never" : `${formatAge(iso, now)} ago`;
}

function Confirm({
  label,
  onConfirm,
}: {
  label: string;
  onConfirm: () => void;
}) {
  const [asking, setAsking] = useState(false);
  if (!asking) {
    return (
      <button className="adm-btn" type="button" aria-label={`Revoke ${label}`} onClick={() => setAsking(true)}>
        Revoke
      </button>
    );
  }
  return (
    <>
      <button className="adm-btn" type="button" aria-label={`Confirm revoke ${label}`} onClick={onConfirm}>
        Really revoke
      </button>
      <button className="adm-btn" type="button" onClick={() => setAsking(false)}>
        Cancel
      </button>
    </>
  );
}

export default function AccessPage() {
  const now = useNow();
  const [tokens, setTokens] = useState<AccessToken[] | null>(null);
  const [sessions, setSessions] = useState<AccessSession[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [needsSignIn, setNeedsSignIn] = useState(false);

  const [reload, setReload] = useState(0);

  useEffect(() => {
    let current = true;
    Promise.all([fetchTokens(), fetchSessions()]).then(
      ([t, s]) => {
        if (!current) return;
        setTokens(t);
        setSessions(s);
        setProblem(null);
        setNeedsSignIn(false);
      },
      (e: unknown) => {
        if (!current) return;
        if (e instanceof AccessError && e.kind === "signin") setNeedsSignIn(true);
        else setProblem(e instanceof Error ? e.message : "Something went wrong");
      },
    );
    return () => {
      current = false;
    };
  }, [reload]);

  const revoke = (action: () => Promise<void>) => {
    action().then(
      () => setReload((n) => n + 1),
      (e: unknown) => setProblem(e instanceof Error ? e.message : "Something went wrong"),
    );
  };

  return (
    <div className="source-page adm">
      <header className="source-head">
        <BackLink />
        <h1 className="source-title">Access</h1>
      </header>
      {needsSignIn && (
        <p className="adm-sub">
          Tokens and sessions can only be managed from a browser signed in with Google. Sign in with Google at /auth/login
          (the tablets on the home network cannot).
        </p>
      )}
      {problem && (
        <p className="failure" role="alert">
          {problem}
        </p>
      )}
      {sessions && (
        <section aria-labelledby="access-sessions">
          <h2 id="access-sessions">Browser sessions</h2>
          <ul className="adm-list">
            {sessions.map((s) => (
              <li key={s.ref}>
                <strong>{s.email ?? "owner"}</strong>
                {s.current && <> · <em>this browser</em></>}
                <span className="adm-sub">
                  {" "}
                  · signed in {when(s.created_at, now)} · last seen {when(s.last_seen_at, now)}
                </span>{" "}
                {!s.current && <Confirm label={`session ${s.ref}`} onConfirm={() => revoke(() => revokeSession(s.ref))} />}
              </li>
            ))}
          </ul>
        </section>
      )}
      {tokens && (
        <section aria-labelledby="access-tokens">
          <h2 id="access-tokens">Machine tokens</h2>
          <ul className="adm-list">
            {tokens.map((t) => (
              <li key={t.id}>
                <strong>{t.name}</strong>
                <span className="adm-sub">
                  {" "}
                  · {t.scope} · last used {when(t.last_used_at, now)}
                  {t.expires_at ? ` · expires ${t.expires_at.slice(0, 10)}` : ""}
                  {t.revoked_at ? ` · revoked ${t.revoked_at.slice(0, 10)}` : ""}
                  {!t.active && !t.revoked_at ? " · expired" : ""}
                </span>{" "}
                {t.active && <Confirm label={t.name} onConfirm={() => revoke(() => revokeToken(t.id))} />}
              </li>
            ))}
          </ul>
          <p className="adm-sub">
            New tokens are made on the server, because the secret is shown once: <code>homeserver token create &lt;name&gt; --scope read</code>
          </p>
        </section>
      )}
    </div>
  );
}
