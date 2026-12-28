import { useState } from "react";

import type { MediaStorage, SeasonSize, StoredItem } from "../../api/mediaStorage";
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
  return ["Series", seasons > 0 ? plural(item.seasons.length, "season") : null, plural(episodes, "episode")]
    .filter(Boolean)
    .join(" · ");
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

function Disk({ storage }: { storage: MediaStorage }) {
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

function Row({ item, max }: { item: StoredItem; max: number }) {
  const [open, setOpen] = useState(false);
  const body = (
    <>
      <span className="storage-line">
        <span className="storage-name">
          <span role="heading" aria-level={3} className="storage-title">
            {item.title}
          </span>
          <span className="storage-facts">{facts(item)}</span>
        </span>
        <span className="storage-size">{formatSize(item.size_bytes)}</span>
      </span>
      <Bar bytes={item.size_bytes} max={max} kind={item.kind} />
    </>
  );
  return (
    <li className="storage-item">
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

/** How much each film and series takes on the server, biggest first. Removal lives on the Films page. */
export function StorageView() {
  const { loaded, failed, storage } = useMediaStorage();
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
            <Row key={i.id} item={i} max={max} />
          ))}
        </ul>
      )}
    </div>
  );
}
