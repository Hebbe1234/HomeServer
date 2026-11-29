import { useEffect, useState } from "react";

import { formatAge } from "../age";
import { fetchReadingList, type OfflineCopies, type ReadingItem, type ReadingList } from "../api/readingList";
import { SourcePage } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

type Sort = "newest" | "oldest";

let unreadCount = 0;

/** The badge number: unread items, or null when none. Updated whenever the page loads. */
export function instapaperBadgeCount(): number | null {
  return unreadCount > 0 ? unreadCount : null;
}

function isUnread(item: ReadingItem): boolean {
  return !item.archived && item.folder !== "archive";
}

function time(item: ReadingItem): number {
  return new Date(item.saved_at).getTime();
}

function oldestUnreadId(items: ReadingItem[]): string | null {
  let best: ReadingItem | null = null;
  for (const item of items) {
    if (isUnread(item) && (best === null || time(item) < time(best))) best = item;
  }
  return best?.id ?? null;
}

/** "412 of 415 saved, 3 gone since you saved them", or null when nothing was ever saved. */
export function copiesSummary(copies: OfflineCopies): string | null {
  if (copies.total === 0) return null;
  const base = `${copies.saved} of ${copies.total} saved`;
  return copies.rescued > 0 ? `${base}, ${copies.rescued} gone since you saved them` : base;
}

function OfflineLinks({ item }: { item: ReadingItem }) {
  if (!item.offline) return null;
  const base = `/instapaper/${encodeURIComponent(item.id)}/offline`;
  return (
    <span className="ip-offline">
      <a href={`${base}?format=html`} target="_blank" rel="noopener noreferrer">
        offline copy
      </a>
      <a href={base} target="_blank" rel="noopener noreferrer" aria-label={`Text of ${item.title}`}>
        text
      </a>
    </span>
  );
}

function ItemRow({
  item,
  now,
  oldest,
  picked,
}: {
  item: ReadingItem;
  now: Date;
  oldest: boolean;
  picked: boolean;
}) {
  const classes = ["ip-item"];
  if (oldest) classes.push("ip-oldest");
  if (picked) classes.push("ip-picked");
  const title = item.url ? (
    <a href={item.url} target="_blank" rel="noopener">
      {item.title}
    </a>
  ) : (
    item.title
  );
  return (
    <li className={classes.join(" ")} data-picked={picked ? "true" : undefined}>
      <h3 className="ip-item-title">
        {item.liked && (
          <span className="ip-star" role="img" aria-label="Liked">
            ★
          </span>
        )}
        {title}
      </h3>
      <p>
        {[item.domain, `saved ${formatAge(item.saved_at, now)} ago`].filter(Boolean).join(", ")}
        {oldest && <span className="ip-tag">Oldest unread</span>}
        {picked && <span className="ip-tag">Picked for you</span>}
        <OfflineLinks item={item} />
      </p>
      {item.progress > 0 && (
        <div
          className="ip-progress"
          role="progressbar"
          aria-label="Read so far"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(item.progress * 100)}
        >
          <div className="ip-progress-fill" style={{ width: `${Math.min(item.progress, 1) * 100}%` }} />
        </div>
      )}
    </li>
  );
}

interface ViewProps {
  list: ReadingList;
  now: Date;
  /** Injected in tests; returns a number in [0, 1). */
  random?: () => number;
}

export function InstapaperView({ list, now, random = Math.random }: ViewProps) {
  const [folder, setFolder] = useState<string | null>(null);
  const [sort, setSort] = useState<Sort>("newest");
  const [pickedId, setPickedId] = useState<string | null>(null);

  const oldestId = oldestUnreadId(list.items);
  const shown = list.items.filter((i) => folder === null || i.folder === folder);
  const dir = sort === "newest" ? -1 : 1;
  const sorted = [...shown].sort((a, b) => dir * (time(a) - time(b)));
  const groups = list.folders
    .map((f) => ({ folder: f, items: sorted.filter((i) => i.folder === f.slug) }))
    .filter((g) => g.items.length > 0);
  const unread = shown.filter(isUnread);

  const pick = () => {
    if (unread.length === 0) return;
    const index = Math.min(Math.floor(random() * unread.length), unread.length - 1);
    setPickedId(unread[index]?.id ?? null);
  };

  return (
    <SourcePage
      label="Instapaper"
      updatedAt={list.as_of}
      now={now}
      stale={list.stale}
      empty={list.items.length === 0}
      emptyText="Nothing saved in Instapaper."
    >
      <p className="ip-summary">
        {list.unread_total} unread, {list.folders.map((f) => `${f.title} ${f.count}`).join(", ")}
      </p>
      {copiesSummary(list.copies) && <p className="ip-copies">{copiesSummary(list.copies)}</p>}
      <div className="ip-chips" role="group" aria-label="Folder">
        <button type="button" className="ip-chip" aria-pressed={folder === null} onClick={() => setFolder(null)}>
          All
        </button>
        {list.folders.map((f) => (
          <button
            key={f.slug}
            type="button"
            className="ip-chip"
            aria-pressed={folder === f.slug}
            onClick={() => setFolder(f.slug)}
          >
            {f.title} ({f.count})
          </button>
        ))}
      </div>
      <div className="ip-actions">
        <button type="button" className="ip-chip" onClick={() => setSort(sort === "newest" ? "oldest" : "newest")}>
          Sort: {sort === "newest" ? "Newest first" : "Oldest first"}
        </button>
        <button type="button" className="ip-chip" onClick={pick} disabled={unread.length === 0}>
          Pick one for me
        </button>
      </div>
      {groups.map((g) => (
        <section key={g.folder.slug} className="ip-section" aria-labelledby={`ip-${g.folder.slug}`}>
          <h2 id={`ip-${g.folder.slug}`}>{g.folder.title}</h2>
          <ul className="ip-list">
            {g.items.map((item) => (
              <ItemRow key={item.id} item={item} now={now} oldest={item.id === oldestId} picked={item.id === pickedId} />
            ))}
          </ul>
        </section>
      ))}
      {list.rescued.length > 0 && (
        <section className="ip-section" aria-labelledby="ip-rescued">
          <h2 id="ip-rescued">Rescued</h2>
          <p>Gone from Instapaper, but the saved copy is kept.</p>
          <ul className="ip-list">
            {list.rescued.map((item) => (
              <li key={item.id} className="ip-item">
                <h3 className="ip-item-title">{item.title}</h3>
                <p>
                  {[item.domain, `saved ${formatAge(item.saved_at, now)} ago`].filter(Boolean).join(", ")}
                  <OfflineLinks item={item} />
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </SourcePage>
  );
}

export default function InstapaperPage() {
  const now = useNow();
  const [list, setList] = useState<ReadingList | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetchReadingList(controller.signal).then(
      (data) => {
        unreadCount = data.unread_total;
        setList(data);
        setError(false);
      },
      () => {
        if (!controller.signal.aborted) setError(true);
      },
    );
    return () => controller.abort();
  }, []);

  if (list && !error) return <InstapaperView list={list} now={now} />;
  return <SourcePage label="Instapaper" now={now} error={error} empty={false} />;
}
