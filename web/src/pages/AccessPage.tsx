import { useEffect, useState } from "react";

import { formatAge } from "../age";
import {
  AccessError,
  createFeedToken,
  FEED_SCOPE,
  fetchExposure,
  fetchFeedSettings,
  fetchSessions,
  fetchTokens,
  revokeSession,
  revokeToken,
  type AccessSession,
  type AccessToken,
  type WeekExposure,
  type FeedSettings,
} from "../api/access";
import { BackLink } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

function when(iso: string | null, now: Date): string {
  return iso === null ? "never" : `${formatAge(iso, now)} ago`;
}

function Confirm({ label, onConfirm }: { label: string; onConfirm: () => void }) {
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

function FeedSection({
  settings,
  feed,
  now,
  onChanged,
  onProblem,
}: {
  settings: FeedSettings;
  feed: AccessToken | undefined;
  now: Date;
  onChanged: () => void;
  onProblem: (message: string) => void;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const make = () => {
    createFeedToken().then(
      ({ path }) => {
        setUrl(`webcal://${window.location.host}${path}`);
        setCopied(false);
        onChanged();
      },
      (e: unknown) => onProblem(e instanceof Error ? e.message : "Something went wrong"),
    );
  };
  const copy = () => {
    if (url === null) return;
    navigator.clipboard.writeText(url).then(
      () => setCopied(true),
      () => onProblem("Could not copy; select the link and copy it by hand"),
    );
  };
  const kinds: [string, boolean][] = [
    ["Birthdays", settings.birthdays],
    ["Goals", settings.goals],
    ["Library", settings.library],
    ["Library titles", settings.titles],
  ];

  return (
    <section aria-labelledby="access-feed">
      <h2 id="access-feed">Calendar feed</h2>
      <p className="adm-sub">
        Subscribe your phone calendar to the hub: library due dates, birthdays and goal deadlines. Anyone with the link
        sees these events, so keep it private; revoke it if it leaks.
      </p>
      <ul className="adm-list">
        {kinds.map(([label, on]) => (
          <li key={label}>
            {label}: <strong>{on ? "on" : "off"}</strong>
          </li>
        ))}
      </ul>
      <p className="adm-sub">The kinds are set on the server (FEED_INCLUDE_* settings).</p>
      {url && (
        <p>
          <input className="adm-input" readOnly aria-label="Feed link" value={url} onFocus={(e) => e.target.select()} />{" "}
          <button className="adm-btn" type="button" onClick={copy}>
            Copy link
          </button>
          {copied && <span className="adm-sub"> Copied. This link is shown only now.</span>}
        </p>
      )}
      {feed ? (
        <p>
          <span className="adm-sub">
            A feed link is active (made {when(feed.created_at, now)}
            {feed.last_used_at ? `, last used ${when(feed.last_used_at, now)}` : ", not used yet"}
            ).{" "}
          </span>
          <button className="adm-btn" type="button" aria-label="Rotate feed link" onClick={make}>
            Rotate
          </button>
          <Confirm
            label="feed link"
            onConfirm={() =>
              revokeToken(feed.id).then(
                () => {
                  setUrl(null);
                  onChanged();
                },
                (e: unknown) => onProblem(e instanceof Error ? e.message : "Something went wrong"),
              )
            }
          />
        </p>
      ) : (
        <p>
          <button className="adm-btn" type="button" onClick={make}>
            Create feed link
          </button>
        </p>
      )}
    </section>
  );
}

function ExposureSection({ exposure }: { exposure: WeekExposure }) {
  return (
    <section aria-labelledby="access-exposure">
      <h2 id="access-exposure">Exposure</h2>
      <p className="adm-sub">
        Reads per client and sensitivity since {exposure.week_start}. A level is flagged when this week is more than 5
        times that client&apos;s own weekly average over the four weeks before.
      </p>
      {exposure.tokens.length === 0 ? (
        <p className="adm-sub">No reads this week.</p>
      ) : (
        <ul className="adm-list">
          {exposure.tokens.map((t) => (
            <li key={t.token}>
              <strong>{t.token}</strong>
              {t.spike && (
                <>
                  {" "}
                  · <em>jump over 5x</em>
                </>
              )}
              <span className="adm-sub">
                {" "}
                ·{" "}
                {t.levels.map((l, i) => (
                  <span key={l.sensitivity}>
                    {i > 0 ? ", " : ""}
                    {l.sensitivity} {l.calls}
                    {l.spike ? " (jump)" : ""}
                  </span>
                ))}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function AccessPage() {
  const now = useNow();
  const [tokens, setTokens] = useState<AccessToken[] | null>(null);
  const [sessions, setSessions] = useState<AccessSession[] | null>(null);
  const [feedSettings, setFeedSettings] = useState<FeedSettings | null>(null);
  const [exposure, setExposure] = useState<WeekExposure | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [needsSignIn, setNeedsSignIn] = useState(false);

  const [reload, setReload] = useState(0);

  useEffect(() => {
    let current = true;
    Promise.all([fetchTokens(), fetchSessions(), fetchFeedSettings(), fetchExposure()]).then(
      ([t, s, f, x]) => {
        if (!current) return;
        setTokens(t);
        setSessions(s);
        setFeedSettings(f);
        setExposure(x);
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
          Tokens and sessions can only be managed from a browser signed in with Google. Sign in with Google at
          /auth/login (the tablets on the home network cannot).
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
                {s.current && (
                  <>
                    {" "}
                    · <em>this browser</em>
                  </>
                )}
                <span className="adm-sub">
                  {" "}
                  · signed in {when(s.created_at, now)} · last seen {when(s.last_seen_at, now)}
                </span>{" "}
                {!s.current && (
                  <Confirm label={`session ${s.ref}`} onConfirm={() => revoke(() => revokeSession(s.ref))} />
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      {tokens && feedSettings && (
        <FeedSection
          settings={feedSettings}
          feed={tokens.find((t) => t.scope === FEED_SCOPE && t.active)}
          now={now}
          onChanged={() => setReload((n) => n + 1)}
          onProblem={setProblem}
        />
      )}
      {tokens && (
        <section aria-labelledby="access-tokens">
          <h2 id="access-tokens">Machine tokens</h2>
          <ul className="adm-list">
            {tokens
              .filter((t) => t.scope !== FEED_SCOPE)
              .map((t) => (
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
            New tokens are made on the server, because the secret is shown once:{" "}
            <code>homeserver token create &lt;name&gt; --scope read</code>
          </p>
        </section>
      )}
      {exposure && <ExposureSection exposure={exposure} />}
    </div>
  );
}
