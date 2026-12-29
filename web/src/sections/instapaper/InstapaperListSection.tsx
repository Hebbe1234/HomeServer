import { useId, useState } from "react";

import { formatAge } from "../../age";
import type { ReadingFolder, ReadingItem, ReadingList } from "../../api/readingList";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { OfflineLinks } from "./OfflineLinks";
import { useReadingList } from "./useReadingList";
import { copiesSummary, isUnread, savedTime } from "./words";

type Sort = "newest" | "oldest";

interface Data {
  list: ReadingList;
  now: Date;
}

function oldestUnreadId(items: ReadingItem[]): string | null {
  let best: ReadingItem | null = null;
  for (const item of items) {
    if (isUnread(item) && (best === null || savedTime(item) < savedTime(best))) best = item;
  }
  return best?.id ?? null;
}

function ItemRow({ item, now, oldest, picked }: { item: ReadingItem; now: Date; oldest: boolean; picked: boolean }) {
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

function FolderGroup({ folder, items, now, oldestId, pickedId }: {
  folder: ReadingFolder;
  items: ReadingItem[];
  now: Date;
  oldestId: string | null;
  pickedId: string | null;
}) {
  const heading = useId();
  return (
    <section className="ip-section" aria-labelledby={heading}>
      <h2 id={heading}>{folder.title}</h2>
      <ul className="ip-list">
        {items.map((item) => (
          <ItemRow key={item.id} item={item} now={now} oldest={item.id === oldestId} picked={item.id === pickedId} />
        ))}
      </ul>
    </section>
  );
}

/** Injected `random` returns a number in [0, 1); tests use it. */
export function InstapaperList({ data: { list, now }, random = Math.random }: { data: Data; random?: () => number }) {
  const [folder, setFolder] = useState<string | null>(null);
  const [sort, setSort] = useState<Sort>("newest");
  const [pickedId, setPickedId] = useState<string | null>(null);

  const oldestId = oldestUnreadId(list.items);
  const shown = list.items.filter((i) => folder === null || i.folder === folder);
  const dir = sort === "newest" ? -1 : 1;
  const sorted = [...shown].sort((a, b) => dir * (savedTime(a) - savedTime(b)));
  const groups = list.folders
    .map((f) => ({ folder: f, items: sorted.filter((i) => i.folder === f.slug) }))
    .filter((g) => g.items.length > 0);
  const unread = shown.filter(isUnread);
  const copies = copiesSummary(list.copies);

  const pick = () => {
    if (unread.length === 0) return;
    const index = Math.min(Math.floor(random() * unread.length), unread.length - 1);
    setPickedId(unread[index]?.id ?? null);
  };

  return (
    <>
      {list.as_of && <p className="source-updated">Updated {formatAge(list.as_of, now)} ago</p>}
      {list.stale && (
        <p className="source-stale" role="status">
          This data is out of date.
        </p>
      )}
      <p className="ip-summary">
        {list.unread_total} unread, {list.folders.map((f) => `${f.title} ${f.count}`).join(", ")}
      </p>
      {copies && <p className="ip-copies">{copies}</p>}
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
        <FolderGroup key={g.folder.slug} folder={g.folder} items={g.items} now={now} oldestId={oldestId} pickedId={pickedId} />
      ))}
    </>
  );
}

function Mini({ data: { list, now } }: ViewProps<Data>) {
  const oldest = list.items.find((i) => i.id === oldestUnreadId(list.items));
  return (
    <section className="mini-section" aria-label="Instapaper">
      <h2 className="mini-title">Instapaper</h2>
      <p className="mini-line">{list.unread_total} unread</p>
      {oldest && (
        <p className="mini-line">
          Oldest: {oldest.title}, saved {formatAge(oldest.saved_at, now)} ago
        </p>
      )}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const list = useReadingList();
    return { data: list ? { list, now } : null, relevant: list !== null && list.items.length > 0 };
  },
  Mini,
  Medium: (props) => <InstapaperList data={props.data} />,
  Full: (props) => <InstapaperList data={props.data} />,
});
