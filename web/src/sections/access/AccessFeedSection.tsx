import { useCallback, useId, useState } from "react";

import { type AccessToken, createFeedToken, FEED_SCOPE, type FeedSettings, revokeToken } from "../../api/access";
import { usePolled, usePolledWithRefetch } from "../../hooks/usePolled";
import { useAnswered } from "../answered";
import { useCopies } from "../home/copies";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { Confirm, Problem, REVOKED, SignIn, TOKENS_CHANGED, useChange, useRelevant, when } from "./common";
import { ACCESS_POLL_MS, errorText, feedRequest, tokensRequest } from "./requests";

const TITLE = "Calendar feed";

type Data =
  | { signin: true }
  | { signin: false; settings: FeedSettings; feed: AccessToken | undefined; changed: () => void };

let linkChanges = 0;

/**
 * The new link, held by this copy alone and only in memory: the hub tells the secret once. A later
 * rotate or revoke in any copy makes it dead, so it is dropped then.
 */
function useNewLink(): [string | null, (url: string) => void, () => void] {
  const [changes, mark] = useAnswered("access-feed-link");
  const [link, setLink] = useState<{ url: string; change: string } | null>(null);
  const next = useCallback(() => {
    const change = String(++linkChanges);
    mark(change);
    return change;
  }, [mark]);
  const show = useCallback((url: string) => setLink({ url, change: next() }), [next]);
  const drop = useCallback(() => {
    setLink(null);
    next();
  }, [next]);
  const current = link !== null && Array.from(changes).pop() === link.change;
  return [current ? link.url : null, show, drop];
}

function Feed({ data }: ViewProps<Data>) {
  const heading = useId();
  const now = useSectionNow();
  const [url, showLink, dropLink] = useNewLink();
  const [copied, setCopied] = useState(false);
  const { problem, setProblem, revoke } = useChange(data.signin ? () => {} : data.changed, tokensRequest.load);
  if (data.signin) return <SignIn title={TITLE} />;
  const { settings, feed, changed } = data;

  const make = () => {
    createFeedToken().then(
      ({ path }) => {
        showLink(`webcal://${window.location.host}${path}`);
        setCopied(false);
        setProblem(null);
        changed();
      },
      (e: unknown) => setProblem(errorText(e)),
    );
  };
  const copy = () => {
    if (url === null) return;
    navigator.clipboard.writeText(url).then(
      () => setCopied(true),
      () => setProblem("Could not copy; select the link and copy it by hand"),
    );
  };
  const kinds: [string, boolean][] = [
    ["Birthdays", settings.birthdays],
    ["Goals", settings.goals],
    ["Library", settings.library],
    ["Library titles", settings.titles],
  ];

  return (
    <section aria-labelledby={heading}>
      <h2 id={heading}>{TITLE}</h2>
      <Problem text={problem} />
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
            key={feed.id}
            label="feed link"
            onConfirm={() =>
              revoke(feed.id, async () => {
                await revokeToken(feed.id);
                dropLink();
              })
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

function Mini({ data }: ViewProps<Data>) {
  const now = useSectionNow();
  if (data.signin) return <SignIn title={TITLE} />;
  const { feed } = data;
  return (
    <section className="mini-section" aria-label={TITLE}>
      <h2 className="mini-title">{TITLE}</h2>
      <p className="mini-line">{feed ? "Calendar feed on" : "Calendar feed off"}</p>
      {feed && <p className="mini-line">{feed.last_used_at ? `Last used ${when(feed.last_used_at, now)}` : "Not used yet"}</p>}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const settings = usePolled(feedRequest.load, ACCESS_POLL_MS);
    const { value: tokens, refetch } = usePolledWithRefetch(tokensRequest.load, ACCESS_POLL_MS);
    const copies = useCopies(TOKENS_CHANGED, refetch);
    const changed = useCallback(() => {
      tokensRequest.forget();
      copies();
    }, [copies]);
    const [revoked] = useAnswered(REVOKED);
    const signin = settings?.signin === true || tokens?.signin === true;
    const relevant = useRelevant(signin);
    let data: Data | null = null;
    if (signin) data = { signin: true };
    else if (settings && !settings.signin && tokens && !tokens.signin) {
      const feed = tokens.value.find((t) => t.scope === FEED_SCOPE && t.active && !revoked.has(t.id));
      data = { signin: false, settings: settings.value, feed, changed };
    }
    return { data, relevant: data !== null && relevant };
  },
  Mini,
  Medium: Feed,
  Full: Feed,
});
