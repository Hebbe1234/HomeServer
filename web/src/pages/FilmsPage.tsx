import { useEffect, useState, type ReactNode } from "react";

import { postContrarianVerdict } from "../api/contrarian";
import { decideShelfTrim } from "../api/shelfTrim";
import { addToRadarr, fetchFilms, type Film, type Films, type WatchlistFilm } from "../api/films";
import { fetchStreamingNow, type StreamingNow } from "../api/streaming";
import { ContrarianCard } from "../components/ContrarianCard";
import { ShelfTrimCard } from "../components/ShelfTrimCard";
import { useContrarian } from "../hooks/useContrarian";
import { useShelfTrim } from "../hooks/useShelfTrim";
import { ReadLocally } from "../components/ReadLocally";
import { SourcePage } from "../components/SourcePage";
import { formatDate, formatDayMonth } from "../format";
import { registerSourcePage } from "./registry";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function stars(rating: number): string {
  const whole = Math.floor(rating);
  return "★".repeat(whole) + (rating - whole >= 0.5 ? "½" : "");
}

/** The hub can list one watch twice; keep the first of identical (link, title, watched) entries. */
export function dedupeFilms(films: Film[]): Film[] {
  const seen = new Set<string>();
  return films.filter((f) => {
    const key = `${f.link}|${f.title}|${f.watched}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function whereToWatch(f: WatchlistFilm): string {
  const mine = [...(f.on_shelf ? ["On your shelf"] : []), ...f.services];
  if (mine.length > 0) return mine.join(" · ");
  if (!f.checked) return "Not checked on streaming";
  const elsewhere = f.other_services.length > 0 ? ` · elsewhere: ${f.other_services.join(", ")}` : "";
  return `Not on your services${elsewhere}`;
}

function WatchlistItem({ film, onAdd }: { film: WatchlistFilm; onAdd?: ((link: string) => Promise<void>) | undefined }) {
  const [state, setState] = useState<"idle" | "adding" | "added">("idle");
  const [error, setError] = useState<string | null>(null);
  const wanted = !film.on_shelf && film.services.length === 0 && !film.in_radarr && film.link !== "";

  function add() {
    if (!onAdd) return;
    setState("adding");
    setError(null);
    onAdd(film.link).then(
      () => setState("added"),
      (e: unknown) => {
        setState("idle");
        setError(e instanceof Error ? e.message : "could not add");
      },
    );
  }

  return (
    <li className="lib-item">
      <h3 className="lib-item-title">
        {film.link ? (
          <a href={film.link} target="_blank" rel="noreferrer">
            {film.title}
          </a>
        ) : (
          film.title
        )}
        {film.year != null && <span className="films-year"> ({film.year})</span>}
      </h3>
      <p>{whereToWatch(film)}</p>
      {film.in_radarr && !film.on_shelf && <p>In Radarr</p>}
      {state === "added" && <p>Added to Radarr</p>}
      {wanted && onAdd && state !== "added" && (
        <button type="button" onClick={add} disabled={state === "adding"}>
          {state === "adding" ? "Adding…" : "Add to Radarr"}
        </button>
      )}
      {error && <p role="alert">Not added: {error}</p>}
    </li>
  );
}

export function FilmsView({
  films,
  now,
  streaming,
  trim,
  onAdd,
}: {
  films: Films;
  now: Date;
  streaming?: StreamingNow | null;
  trim?: ReactNode;
  onAdd?: (link: string) => Promise<void>;
}) {
  const watchlist = films.watchlist ?? [];
  const entries = dedupeFilms(films.films);
  const counts = new Map(films.monthly_counts.map((m) => [m.month, m.count]));
  const max = Math.max(1, ...counts.values());
  const total = [...counts.values()].reduce((a, b) => a + b, 0);
  return (
    <SourcePage label="Films" updatedAt={films.as_of} now={now} stale={films.stale} empty={entries.length === 0 && watchlist.length === 0}>
      {trim}
      <p className="lib-summary">
        {total} film{total === 1 ? "" : "s"} in {films.year}
        {films.average_rating != null ? `, average ${films.average_rating.toFixed(2)} of 5` : ""}
      </p>
      {streaming && !streaming.stale && streaming.films.length > 0 && (
        <section className="lib-section" aria-labelledby="films-streaming">
          <h2 id="films-streaming">Now streaming</h2>
          <ul className="lib-list">
            {streaming.films.map((f) => (
              <li key={f.link} className="lib-item">
                <h3 className="lib-item-title">
                  <a href={f.link} target="_blank" rel="noreferrer">
                    {f.title}
                  </a>
                  {f.year != null && <span className="films-year"> ({f.year})</span>}
                </h3>
                <p>
                  {f.services.join(", ")} · since {formatDayMonth(f.available_since)}
                </p>
              </li>
            ))}
          </ul>
          <p className="films-attribution">{streaming.attribution}</p>
        </section>
      )}
      {watchlist.length > 0 && (
        <section className="lib-section" aria-labelledby="films-watchlist">
          <h2 id="films-watchlist">Watchlist ({watchlist.length})</h2>
          <ul className="lib-list">
            {watchlist.map((f) => (
              <WatchlistItem key={f.link || f.title} film={f} onAdd={films.can_add ? onAdd : undefined} />
            ))}
          </ul>
        </section>
      )}
      <section className="lib-section" aria-labelledby="films-months">
        <h2 id="films-months">Per month in {films.year}</h2>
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
      </section>
      <section className="lib-section" aria-labelledby="films-recent">
        <h2 id="films-recent">Recently watched</h2>
        <ul className="lib-list">
          {entries.map((f) => (
            <li key={`${f.link}|${f.watched}`} className="lib-item">
              <h3 className="lib-item-title">
                {f.link ? (
                  <a href={f.link} target="_blank" rel="noreferrer">
                    {f.title}
                  </a>
                ) : (
                  f.title
                )}
                {f.year != null && <span className="films-year"> ({f.year})</span>}
              </h3>
              <ReadLocally url={f.ark_url} />
              <p>
                {f.rating != null && <span className="lib-accent">{stars(f.rating)}</span>}
                {f.rating != null && " · "}
                {formatDate(f.watched).weekdayShort} {formatDayMonth(f.watched)}
                {f.rewatch && <span className="lib-tag films-rewatch">Rewatch</span>}
              </p>
            </li>
          ))}
        </ul>
      </section>
    </SourcePage>
  );
}

export function FilmsPage() {
  const [films, setFilms] = useState<Films | null>(null);
  const [failed, setFailed] = useState(false);
  const [streaming, setStreaming] = useState<StreamingNow | null>(null);
  const [now] = useState(() => new Date());
  const shelfTrim = useShelfTrim();
  const contrarian = useContrarian();

  useEffect(() => {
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
  }, []);

  if (films && !failed) {
    const trim = (
      <>
        <ContrarianCard pick={contrarian} onVerdict={postContrarianVerdict} />
        <ShelfTrimCard trim={shelfTrim} onDecide={(key, decision, confirm) => decideShelfTrim(key, decision, confirm)} />
      </>
    );
    return <FilmsView films={films} now={now} streaming={streaming} trim={trim} onAdd={addToRadarr} />;
  }
  return <SourcePage label="Films" now={now} error={failed} empty={false} />;
}

registerSourcePage({ id: "letterboxd", label: "Films", Page: FilmsPage });
