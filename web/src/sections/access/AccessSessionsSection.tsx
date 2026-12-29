import { useCallback, useId } from "react";

import { type AccessSession, revokeSession } from "../../api/access";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useAnswered } from "../answered";
import { useCopies } from "../home/copies";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { Confirm, latest, MEDIUM_ROWS, MoreLink, Problem, REVOKED, SignIn, useChange, useRelevant, when } from "./common";
import { ACCESS_POLL_MS, sessionsRequest } from "./requests";

const ID = "access-sessions";
const TITLE = "Browser sessions";

type Data = { signin: true } | { signin: false; sessions: AccessSession[]; changed: () => void };

function List({ data, limit }: { data: Data; limit?: number }) {
  const heading = useId();
  const now = useSectionNow();
  const { problem, revoke } = useChange(data.signin ? () => {} : data.changed, sessionsRequest.load);
  if (data.signin) return <SignIn title={TITLE} />;
  const shown = data.sessions.slice(0, limit);
  return (
    <section aria-labelledby={heading}>
      <h2 id={heading}>{TITLE}</h2>
      <Problem text={problem} />
      <ul className="adm-list">
        {shown.map((s) => (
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
            {!s.current && <Confirm label={`session ${s.ref}`} onConfirm={() => revoke(s.ref, () => revokeSession(s.ref))} />}
          </li>
        ))}
      </ul>
      <MoreLink id={ID} count={data.sessions.length - shown.length} />
    </section>
  );
}

function Full({ data }: ViewProps<Data>) {
  return <List data={data} />;
}

function Medium({ data }: ViewProps<Data>) {
  return <List data={data} limit={MEDIUM_ROWS} />;
}

function Mini({ data }: ViewProps<Data>) {
  const now = useSectionNow();
  if (data.signin) return <SignIn title={TITLE} />;
  const count = data.sessions.length;
  const seen = latest(data.sessions.map((s) => s.last_seen_at));
  return (
    <section className="mini-section" aria-label={TITLE}>
      <h2 className="mini-title">{TITLE}</h2>
      <p className="mini-line">{count === 1 ? "1 browser session" : `${count} browser sessions`}</p>
      {seen && <p className="mini-line">Last seen {when(seen, now)}</p>}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const { value, refetch } = usePolledWithRefetch(sessionsRequest.load, ACCESS_POLL_MS);
    const copies = useCopies(ID, refetch);
    const changed = useCallback(() => {
      sessionsRequest.forget();
      copies();
    }, [copies]);
    const relevant = useRelevant(value?.signin === true);
    const [revoked] = useAnswered(REVOKED);
    const data: Data | null =
      value && (value.signin ? value : { signin: false, sessions: value.value.filter((s) => !revoked.has(s.ref)), changed });
    return { data, relevant: data !== null && relevant };
  },
  Mini,
  Medium,
  Full,
});
