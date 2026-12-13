import { useEffect, useState, type ReactNode } from "react";

import { postContrarianVerdict } from "../api/contrarian";
import { decideShelfTrim } from "../api/shelfTrim";
import { fetchFilms, type Film, type Films } from "../api/films";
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

export function FilmsView({
  films,
  now,
  streaming,
  trim,
}: {
  films: Films;
  now: Date;
  streaming?: StreamingNow | null;
  trim?: ReactNode;
}) {
  const entries = dedupeFilms(films.films);
  const counts = new Map(films.monthly_counts.map((m) => [m.month, m.count]));
  const max = Math.max(1, ...counts.values());
  const total = [...counts.values()].reduce((a, b) => a + b, 0);
  return (
    <SourcePage label="Films" updatedAt={films.as_of} now={now} stale={films.stale} empty={entries.length === 0}>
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
    return <FilmsView films={films} now={now} streaming={streaming} trim={trim} />;
  }
  return <SourcePage label="Films" now={now} error={failed} empty={false} />;
}

registerSourcePage({ id: "letterboxd", label: "Films", Page: FilmsPage });
