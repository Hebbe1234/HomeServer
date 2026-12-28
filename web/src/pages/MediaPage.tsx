import { useEffect, useMemo, useState } from "react";

import { postContrarianVerdict } from "../api/contrarian";
import { fetchFilms, type Films } from "../api/films";
import type { MediaItem } from "../api/media";
import { fetchSeries, type Series } from "../api/series";
import { decideShelfTrim } from "../api/shelfTrim";
import { fetchStreamingNow, type StreamingNow } from "../api/streaming";
import { ContrarianCard } from "../components/ContrarianCard";
import { ShelfTrimCard } from "../components/ShelfTrimCard";
import { SourcePage } from "../components/SourcePage";
import { MediaDialog } from "../components/media/MediaDialog";
import { MediaFilters, type TypeFilter } from "../components/media/MediaFilters";
import { MediaHero } from "../components/media/MediaHero";
import { MediaRow } from "../components/media/MediaRow";
import { StorageView } from "../components/media/StorageView";
import { FilmDialog } from "../components/media/FilmDialog";
import { FilmRow } from "../components/media/FilmRow";
import { diaryEntries, seriesRows, streamingEntries, watchlistEntries, type FilmEntry } from "../components/media/filmEntries";
import { useContrarian } from "../hooks/useContrarian";
import { useGuest } from "../hooks/useGuest";
import { useMedia } from "../hooks/useMedia";
import { useNow } from "../hooks/useNow";
import { useShelfTrim } from "../hooks/useShelfTrim";
import { InfoNote } from "../components/InfoNote";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The Letterboxd lists and what newly streams. Asks for nothing while `hidden` (guest mode). */
function useFilmLists(hidden: boolean) {
  const [films, setFilms] = useState<Films | null>(null);
  const [failed, setFailed] = useState(false);
  const [streaming, setStreaming] = useState<StreamingNow | null>(null);
  useEffect(() => {
    if (hidden) return;
    const controller = new AbortController();
    fetchFilms(controller.signal).then(
      (data) => {
        setFilms(data);
        setFailed(false);
      },
      () => {
        if (!controller.signal.aborted) setFailed(true);
      },
    );
    // The streaming list is a bonus: a failure just leaves it out.
    fetchStreamingNow(controller.signal).then(setStreaming, () => {});
    return () => controller.abort();
  }, [hidden]);
  return hidden ? { films: null, failed: false, streaming: null } : { films, failed, streaming };
}

/** The Simkl series lists. Asks for nothing while `hidden` (guest mode). */
function useSeriesLists(hidden: boolean) {
  const [series, setSeries] = useState<Series[]>([]);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (hidden) return;
    const controller = new AbortController();
    fetchSeries(controller.signal).then(
      (data) => {
        setSeries(data);
        setFailed(false);
      },
      () => {
        if (!controller.signal.aborted) setFailed(true);
      },
    );
    return () => controller.abort();
  }, [hidden]);
  return useMemo(
    () => (hidden ? { rows: [], failed: false } : { rows: seriesRows(series), failed }),
    [hidden, series, failed],
  );
}

/** This year in numbers, above the recently watched row. */
function YearInFilms({ films }: { films: Films }) {
  const counts = new Map(films.monthly_counts.map((m) => [m.month, m.count]));
  const max = Math.max(1, ...counts.values());
  const total = [...counts.values()].reduce((a, b) => a + b, 0);
  return (
    <div className="media-year">
      <p>
        {total} film{total === 1 ? "" : "s"} in {films.year}
        {films.average_rating != null ? `, average ${films.average_rating.toFixed(2)} of 5` : ""}
      </p>
      <ol className="films-months" aria-label="Films per month">
        {MONTHS.map((name, i) => {
          const n = counts.get(i + 1) ?? 0;
          return (
            <li key={name} className="films-month">
              <span className="films-bar" style={{ height: `${(n / max) * 100}%` }} title={`${n}`} />
              <span className="films-month-name">{name}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function Contrarian() {
  const pick = useContrarian();
  return <ContrarianCard pick={pick} onVerdict={postContrarianVerdict} />;
}

function LeavingSoon() {
  const trim = useShelfTrim();
  return <ShelfTrimCard trim={trim} onDecide={(key, decision, confirm) => decideShelfTrim(key, decision, confirm)} />;
}

/** The homebox library and the film lists, laid out like a streaming site. */
export default function MediaPage({ view: startView }: { view?: "storage" | undefined }) {
  const now = useNow();
  const { loaded, failed, media } = useMedia();
  const [view, setView] = useState<"browse" | "storage">(startView ?? "browse");
  const [query, setQuery] = useState("");
  const [type, setType] = useState<TypeFilter>("movie");
  const [genre, setGenre] = useState<string | null>(null);
  const [open, setOpen] = useState<MediaItem | null>(null);

  const { guestOn } = useGuest();
  const { films, failed: filmsFailed, streaming } = useFilmLists(guestOn);
  const { rows: seriesLists, failed: seriesFailed } = useSeriesLists(guestOn);
  const [openFilm, setOpenFilm] = useState<FilmEntry | null>(null);
  const [added, setAdded] = useState<ReadonlySet<string>>(new Set());
  const watchlist = useMemo(() => (films ? watchlistEntries(films) : []), [films]);
  const diary = useMemo(() => (films ? diaryEntries(films) : []), [films]);
  const arrived = useMemo(
    () => (films && streaming && !streaming.stale ? streamingEntries(streaming.films) : []),
    [films, streaming],
  );

  const needle = query.trim().toLowerCase();
  // The type chip only picks which rows show; a search or a genre turns the page into results.
  const filtering = needle !== "" || genre !== null;
  const showMovies = type !== "series";
  const showSeries = type !== "movie";
  const results = useMemo(
    () =>
      (media?.items ?? []).filter(
        (i) =>
          (needle === "" || i.title.toLowerCase().includes(needle)) &&
          (type === "all" || i.kind === type) &&
          (genre === null || i.genres.includes(genre)),
      ),
    [media, needle, type, genre],
  );

  // What is on the server, newest first.
  const [localMovies, localSeries] = useMemo(() => {
    const newest = [...(media?.items ?? [])].sort((a, b) => (b.added ?? "").localeCompare(a.added ?? ""));
    return [newest.filter((i) => i.kind === "movie"), newest.filter((i) => i.kind === "series")];
  }, [media]);

  const genreNames = useMemo(
    () =>
      [...new Set([...(media?.items ?? []), ...watchlist, ...arrived].flatMap((i) => i.genres))].sort((a, b) =>
        a.localeCompare(b),
      ),
    [media, watchlist, arrived],
  );

  // The film lists under the same filters. Series have no place among them.
  const matching = (list: FilmEntry[]) =>
    !filtering || type === "series"
      ? []
      : list.filter((f) => f.title.toLowerCase().includes(needle) && (genre === null || f.genres.includes(genre)));
  const foundStreaming = matching(arrived);
  const foundWatchlist = matching(watchlist);
  const foundWatched = matching(diary);
  // Simkl sends no genres, so a genre filter leaves the series lists out.
  const foundSeries = (!filtering || !showSeries || genre !== null ? [] : seriesLists)
    .map((row) => ({ ...row, entries: row.entries.filter((s) => s.title.toLowerCase().includes(needle)) }))
    .filter((row) => row.entries.length > 0);
  const found =
    results.length +
    foundStreaming.length +
    foundWatchlist.length +
    foundWatched.length +
    foundSeries.reduce((n, row) => n + row.entries.length, 0);

  const filmRows = films && (
    <>
      {films.stale && <p className="source-stale">Your film lists are out of date.</p>}
      {streaming && arrived.length > 0 && (
        <>
          <FilmRow title="Now streaming" films={arrived} onOpen={setOpenFilm} />
          <InfoNote text={streaming.attribution} />
        </>
      )}
      {watchlist.length > 0 && <FilmRow title={`Watchlist (${watchlist.length})`} films={watchlist} onOpen={setOpenFilm} />}
      <YearInFilms films={films} />
      {diary.length > 0 && <FilmRow title="Recently watched" films={diary} onOpen={setOpenFilm} />}
      <Contrarian />
    </>
  );

  return (
    <div className="media-page">
      <SourcePage
        label="Media"
        updatedAt={media?.as_of ?? null}
        now={now}
        stale={view === "browse" && media?.stale}
      >
        <div className="media-chips media-views" role="group" aria-label="View">
          {(["browse", "storage"] as const).map((v) => (
            <button key={v} type="button" className="media-chip" aria-pressed={view === v} onClick={() => setView(v)}>
              {v === "browse" ? "Browse" : "Storage"}
            </button>
          ))}
        </div>
        {view === "storage" && (
          <>
            <LeavingSoon />
            <StorageView />
          </>
        )}
        {view === "browse" && (
          <>
            {failed && (
              <p className="source-error" role="alert">
                Could not reach Media
              </p>
            )}
            {filmsFailed && (
              <p className="source-error" role="alert">
                Could not load your film lists
              </p>
            )}
            {seriesFailed && (
              <p className="source-error" role="alert">
                Could not load your series lists
              </p>
            )}
            {loaded && !failed && media === null && (
              <p className="empty">No media yet. The library has not been read from Jellyfin.</p>
            )}
            {(media || films || seriesLists.length > 0) && (
              <MediaFilters
                query={query}
                onQuery={setQuery}
                type={type}
                onType={setType}
                genres={genreNames}
                genre={genre}
                onGenre={setGenre}
              />
            )}
            {filtering ? (
              <>
                {results.length > 0 && <MediaRow title="Results" items={results} onOpen={setOpen} wrap />}
                {foundStreaming.length > 0 && (
                  <FilmRow title="Now streaming" films={foundStreaming} onOpen={setOpenFilm} wrap />
                )}
                {foundWatchlist.length > 0 && (
                  <FilmRow title={`Watchlist (${foundWatchlist.length})`} films={foundWatchlist} onOpen={setOpenFilm} wrap />
                )}
                {foundWatched.length > 0 && (
                  <FilmRow title="Recently watched" films={foundWatched} onOpen={setOpenFilm} wrap />
                )}
                {foundSeries.map((row) => (
                  <FilmRow key={row.title} title={row.title} films={row.entries} onOpen={setOpenFilm} wrap />
                ))}
                {found === 0 && <p className="empty">Nothing matches these filters.</p>}
              </>
            ) : (
              <>
                {media?.hero && (type === "all" || media.hero.kind === type) && <MediaHero item={media.hero} jellyfinWeb={media.jellyfin_web} />}
                {showMovies && localMovies.length > 0 && <MediaRow title="Local movies" items={localMovies} onOpen={setOpen} />}
                {showSeries && localSeries.length > 0 && <MediaRow title="Local series" items={localSeries} onOpen={setOpen} />}
                {showSeries && seriesLists.map((row) => (
                  <FilmRow key={row.title} title={row.title} films={row.entries} onOpen={setOpenFilm} />
                ))}
                {showMovies && filmRows}
              </>
            )}
          </>
        )}
      </SourcePage>
      {open && <MediaDialog item={open} jellyfinWeb={media?.jellyfin_web} onClose={() => setOpen(null)} />}
      {openFilm && !guestOn && (
        <FilmDialog
          film={openFilm}
          added={added.has(openFilm.link)}
          onAdded={(link) => setAdded((old) => new Set(old).add(link))}
          onClose={() => setOpenFilm(null)}
        />
      )}
    </div>
  );
}
