import { useState } from "react";

import {
  deleteMarked,
  setMarked,
  type DeleteResult,
  type MarkRef,
  type MediaStorage,
  type SeasonSize,
  type StoredItem,
} from "../../api/mediaStorage";
import { useMediaStorage } from "../../hooks/useMediaStorage";
import { MediaFilters, type TypeFilter } from "./MediaFilters";

const GB = 1024 ** 3;

/** "700 MB", "7.8 GB", "121 GB", "2.5 TB" (binary units, like the "Leaving soon" card). */
export function formatSize(bytes: number): string {
  if (bytes >= 1024 * GB) return `${(bytes / (1024 * GB)).toFixed(1)} TB`;
  if (bytes >= GB) return `${(bytes / GB).toFixed(bytes < 10 * GB ? 1 : 0)} GB`;
  return `${Math.round(bytes / 1024 ** 2)} MB`;
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function facts(item: StoredItem): string {
  if (item.kind === "movie") return item.year ? `Film · ${item.year}` : "Film";
  const episodes = item.seasons.reduce((sum, s) => sum + s.episodes, 0);
  const seasons = item.seasons.filter((s) => s.number !== 0 && s.number !== null).length;
  return ["Series", seasons > 0 ? plural(seasons, "season") : null, plural(episodes, "episode")]
    .filter(Boolean)
    .join(" · ");
}

/** "1 season marked", for a series that is not marked as a whole. */
function seasonsMarked(item: StoredItem): string | null {
  const n = item.marked ? 0 : item.seasons.filter((s) => s.marked).length;
  return n > 0 ? `${plural(n, "season")} marked` : null;
}

/** What the bar counts and deletes: whole titles, else their marked seasons. */
interface Pick extends MarkRef {
  name: string;
  size_bytes: number;
  kind: StoredItem["kind"];
}

export function picks(items: StoredItem[]): Pick[] {
  return items.flatMap((i) => {
    const whole = { id: i.id, season: null, name: i.title, size_bytes: i.size_bytes, kind: i.kind };
    if (i.marked) return [whole];
    return i.seasons
      .filter((s) => s.marked)
      .map((s) => ({ ...whole, season: s.number, name: `${i.title}, ${seasonName(s)}`, size_bytes: s.size_bytes }));
  });
}

function seasonName(season: SeasonSize): string {
  if (season.number === null) return "Other episodes";
  return season.number === 0 ? "Specials" : `Season ${season.number}`;
}

/** A thin bar showing `bytes` against the biggest title. Decorative: the size is written beside it. */
function Bar({ bytes, max, kind }: { bytes: number; max: number; kind: StoredItem["kind"] }) {
  return (
    <span className="storage-bar" aria-hidden="true">
      <span className={`storage-fill storage-${kind}`} style={{ width: `${max > 0 ? (bytes / max) * 100 : 0}%` }} />
    </span>
  );
}

export function Disk({ storage }: { storage: MediaStorage }) {
  const { disk, movies_bytes: movies, series_bytes: series } = storage;
  const parts = [
    { id: "movie", label: "Movies", bytes: movies },
    { id: "series", label: "Series", bytes: series },
    ...(disk
      ? [
          { id: "other", label: "Other", bytes: Math.max(0, disk.used_bytes - movies - series) },
          { id: "free", label: "Free", bytes: disk.free_bytes },
        ]
      : []),
  ];
  const total = parts.reduce((sum, p) => sum + p.bytes, 0);
  return (
    <section className="storage-disk" aria-label="Disk space">
      <p className="storage-headline">
        {disk
          ? `${formatSize(disk.free_bytes)} free of ${formatSize(disk.total_bytes)}`
          : `${formatSize(movies + series)} of movies and series`}
      </p>
      <div className="storage-meter" aria-hidden="true">
        {parts
          .filter((p) => p.bytes > 0)
          .map((p) => (
            <span
              key={p.id}
              className={`storage-fill storage-${p.id}`}
              style={{ flexGrow: p.bytes / total }}
              title={`${p.label}: ${formatSize(p.bytes)}`}
            />
          ))}
      </div>
      <ul className="storage-legend">
        {parts.map((p) => (
          <li key={p.id}>
            <span className={`storage-key storage-${p.id}`} aria-hidden="true" />
            {p.label} {formatSize(p.bytes)}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Row({
  item,
  max,
  onMark,
}: {
  item: StoredItem;
  max: number;
  onMark: (season: number | null, marked: boolean) => void;
}) {
  const [open, setOpen] = useState(false);
  const body = (
    <>
      <span className="storage-line">
        <span className="storage-name">
          <span role="heading" aria-level={3} className="storage-title">
            {item.title}
          </span>
          <span className="storage-facts">{[facts(item), seasonsMarked(item)].filter(Boolean).join(" · ")}</span>
        </span>
        <span className="storage-size">{formatSize(item.size_bytes)}</span>
      </span>
      <Bar bytes={item.size_bytes} max={max} kind={item.kind} />
    </>
  );
  return (
    <li className="storage-item">
      <label className="storage-mark">
        <input
          type="checkbox"
          checked={item.marked}
          aria-label={`Mark ${item.title} for deletion`}
          onChange={(e) => onMark(null, e.target.checked)}
        />
      </label>
      {item.seasons.length > 0 ? (
        <button type="button" className="storage-row" aria-expanded={open} onClick={() => setOpen(!open)}>
          {body}
        </button>
      ) : (
        <div className="storage-row">{body}</div>
      )}
      {open && (
        <ul className="storage-seasons" aria-label={`Seasons of ${item.title}`}>
          {item.seasons.map((s) => (
            <li key={s.number ?? "unknown"}>
              {s.number !== null && (
                <label className="storage-mark">
                  <input
                    type="checkbox"
                    checked={item.marked || s.marked}
                    disabled={item.marked}
                    aria-label={`Mark ${item.title}, ${seasonName(s)} for deletion`}
                    onChange={(e) => onMark(s.number, e.target.checked)}
                  />
                </label>
              )}
              <span className="storage-line">
                <span className="storage-name">
                  <span>{seasonName(s)}</span>
                  <span className="storage-facts">{plural(s.episodes, "episode")}</span>
                </span>
                <span className="storage-size">{formatSize(s.size_bytes)}</span>
              </span>
              <Bar bytes={s.size_bytes} max={item.size_bytes} kind="series" />
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

/** The bar for the marked titles: how much they hold, and the one confirmation before deleting. */
function Marked({ items, onDelete }: { items: Pick[]; onDelete: (refs: MarkRef[]) => Promise<void> }) {
  // The entries listed in the confirmation: exactly these are deleted, even if more get marked meanwhile.
  const [asking, setAsking] = useState<Pick[] | null>(null);
  const [busy, setBusy] = useState(false);
  const size = (list: Pick[]) => formatSize(list.reduce((sum, i) => sum + i.size_bytes, 0));
  return (
    <div className="storage-marked">
      {asking ? (
        <div role="alertdialog" aria-label="Delete marked titles">
          <p>
            Delete {plural(asking.length, "item")} and their files ({size(asking)})? This cannot be undone.
            {asking.some((i) => i.kind === "series" && i.season === null) && " Deleted series get no new episodes."}
            {asking.some((i) => i.season !== null) && " Deleted seasons are not downloaded again."}
          </p>
          <ul>
            {asking.map((i) => (
              <li key={`${i.id} ${i.season}`}>
                {i.name} ({formatSize(i.size_bytes)})
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="media-chip"
            disabled={busy}
            onClick={() => {
              setBusy(true);
              void onDelete(asking.map(({ id, season }) => ({ id, season }))).then(() => {
                setBusy(false);
                setAsking(null);
              });
            }}
          >
            {busy ? "Deleting…" : "Yes, delete permanently"}
          </button>
          <button type="button" className="media-chip" disabled={busy} onClick={() => setAsking(null)}>
            Cancel
          </button>
        </div>
      ) : (
        <>
          <span>
            {items.length} marked · {size(items)}
          </span>
          <button type="button" className="media-chip" onClick={() => setAsking(items)}>
            Delete marked
          </button>
        </>
      )}
    </div>
  );
}

function Outcome({ result }: { result: DeleteResult }) {
  return (
    <>
      {result.deleted.length > 0 && <p role="status">Deleted {plural(result.deleted.length, "item")}.</p>}
      {result.failed.length > 0 && (
        <div className="source-error" role="alert">
          {result.failed.map((f) => (
            <p key={`${f.title} ${f.reason}`}>
              {f.title}: {f.reason}
            </p>
          ))}
        </div>
      )}
    </>
  );
}

/** How much each film and series takes on the server, biggest first; mark titles to delete them. */
export function StorageView() {
  const { loaded, failed, storage, reload, markLocally, saving } = useMediaStorage();
  const [result, setResult] = useState<DeleteResult | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [type, setType] = useState<TypeFilter>("all");

  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not load the sizes.
      </p>
    );
  }
  if (!loaded) return null;
  if (!storage) return <p className="empty">The sizes have not been read from Jellyfin yet.</p>;

  const needle = query.trim().toLowerCase();
  const shown = storage.items.filter(
    (i) => (type === "all" || i.kind === type) && i.title.toLowerCase().includes(needle),
  );
  const max = Math.max(0, ...storage.items.map((i) => i.size_bytes));
  const marked = picks(storage.items);

  const mark = (ref: MarkRef, on: boolean) => {
    setProblem(null);
    setResult(null);
    markLocally(ref, on);
    saving(setMarked(ref, on)).catch(() => {
      setProblem("Could not save that mark.");
      reload();
    });
  };
  const remove = (refs: MarkRef[]) => {
    setProblem(null);
    setResult(null);
    return saving(deleteMarked(refs)).then(
      (r) => {
        setResult(r);
        reload();
      },
      () => {
        setProblem("The delete request failed. Check the list before trying again.");
        reload();
      },
    );
  };
  return (
    <div className="storage">
      {storage.stale && <p className="source-stale">These sizes are out of date.</p>}
      <Disk storage={storage} />
      <MediaFilters query={query} onQuery={setQuery} type={type} onType={setType} genres={[]} genre={null} onGenre={() => {}} />
      {storage.items.length === 0 ? (
        <p className="empty">No movies or series on disk yet.</p>
      ) : shown.length === 0 ? (
        <p className="empty">Nothing matches these filters.</p>
      ) : (
        <ul className="storage-list" aria-label="Titles by size">
          {shown.map((i) => (
            <Row key={i.id} item={i} max={max} onMark={(season, on) => mark({ id: i.id, season }, on)} />
          ))}
        </ul>
      )}
      {problem && (
        <p className="source-error" role="alert">
          {problem}
        </p>
      )}
      {result && <Outcome result={result} />}
      {marked.length > 0 && <Marked items={marked} onDelete={remove} />}
    </div>
  );
}
