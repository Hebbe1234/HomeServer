import { useCallback, useId } from "react";

import { type AccessToken, FEED_SCOPE, revokeToken } from "../../api/access";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useAnswered } from "../answered";
import { useCopies } from "../home/copies";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { Confirm, latest, MEDIUM_ROWS, MoreLink, Problem, REVOKED, SignIn, TOKENS_CHANGED, useChange, useRelevant, when } from "./common";
import { ACCESS_POLL_MS, tokensRequest } from "./requests";

const ID = "access-tokens";
const TITLE = "Machine tokens";

type Data = { signin: true } | { signin: false; tokens: AccessToken[]; changed: () => void };

function List({ data, short }: { data: Data; short?: boolean }) {
  const heading = useId();
  const now = useSectionNow();
  const { problem, revoke } = useChange(data.signin ? () => {} : data.changed, tokensRequest.load);
  if (data.signin) return <SignIn title={TITLE} />;
  // The short view leaves out what is revoked or expired.
  const shown = short ? data.tokens.filter((t) => t.active).slice(0, MEDIUM_ROWS) : data.tokens;
  return (
    <section aria-labelledby={heading}>
      <h2 id={heading}>{TITLE}</h2>
      <Problem text={problem} />
      <ul className="adm-list">
        {shown.map((t) => (
          <li key={t.id}>
            <strong>{t.name}</strong>
            <span className="adm-sub">
              {" "}
              · {t.scope} · last used {when(t.last_used_at, now)}
              {t.expires_at ? ` · expires ${t.expires_at.slice(0, 10)}` : ""}
              {t.revoked_at ? ` · revoked ${t.revoked_at.slice(0, 10)}` : ""}
              {!t.active && !t.revoked_at ? " · expired" : ""}
            </span>{" "}
            {t.active && <Confirm label={t.name} onConfirm={() => revoke(t.id, () => revokeToken(t.id))} />}
          </li>
        ))}
      </ul>
      {short ? (
        <MoreLink id={ID} count={data.tokens.length - shown.length} />
      ) : (
        <p className="adm-sub">
          New tokens are made on the server, because the secret is shown once:{" "}
          <code>homeserver token create &lt;name&gt; --scope read</code>
        </p>
      )}
    </section>
  );
}

function Full({ data }: ViewProps<Data>) {
  return <List data={data} />;
}

function Medium({ data }: ViewProps<Data>) {
  return <List data={data} short />;
}

function Mini({ data }: ViewProps<Data>) {
  const now = useSectionNow();
  if (data.signin) return <SignIn title={TITLE} />;
  const active = data.tokens.filter((t) => t.active);
  const used = latest(active.map((t) => t.last_used_at));
  const count = active.length;
  return (
    <section className="mini-section" aria-label={TITLE}>
      <h2 className="mini-title">{TITLE}</h2>
      <p className="mini-line">
        {count === 0 ? "No machine tokens" : count === 1 ? "1 machine token" : `${count} machine tokens`}
      </p>
      {count > 0 && <p className="mini-line">{used ? `Last used ${when(used, now)}` : "Never used"}</p>}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const { value, refetch } = usePolledWithRefetch(tokensRequest.load, ACCESS_POLL_MS);
    const copies = useCopies(TOKENS_CHANGED, refetch);
    const changed = useCallback(() => {
      tokensRequest.forget();
      copies();
    }, [copies]);
    const relevant = useRelevant(value?.signin === true);
    const [revoked] = useAnswered(REVOKED);
    // The calendar feed's token is shown by the feed section.
    const shown = (all: AccessToken[]) =>
      all
        .filter((t) => t.scope !== FEED_SCOPE)
        .map((t) => (t.active && revoked.has(t.id) ? { ...t, active: false, revoked_at: new Date().toISOString() } : t));
    const data: Data | null = value && (value.signin ? value : { signin: false, tokens: shown(value.value), changed });
    return { data, relevant: data !== null && relevant };
  },
  Mini,
  Medium,
  Full,
});
