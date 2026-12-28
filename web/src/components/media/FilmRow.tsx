import { useState } from "react";

import type { FilmEntry } from "./filmEntries";

/** The poster, or a title tile when there is none (or it will not load). */
export function FilmPoster({ film, className }: { film: FilmEntry; className: string }) {
  const [broken, setBroken] = useState(false);
  if (film.tmdbId === null || broken) {
    return (
      <div className={`${className} media-poster-missing`} role="img" aria-label={film.title}>
        {film.title}
      </div>
    );
  }
  return (
    <img
      className={className}
      src={`/${film.series ? "series" : "films"}/poster/${film.tmdbId}`}
      alt={film.title}
      loading="lazy"
      onError={() => setBroken(true)}
    />
  );
}

/** A shelf of film posters, the same look as the library rows. */
export function FilmRow({
  title,
  films,
  onOpen,
  wrap,
}: {
  title: string;
  films: FilmEntry[];
  onOpen: (film: FilmEntry) => void;
  wrap?: boolean;
}) {
  return (
    <section className="media-row" aria-label={title}>
      <h2 className="media-row-title">{title}</h2>
      <ul className={wrap ? "media-row-list media-row-wrap" : "media-row-list"}>
        {films.map((film) => (
          <li key={film.key} className="media-row-item">
            <button type="button" className="media-tile-button" onClick={() => onOpen(film)}>
              <figure className="media-tile">
                <FilmPoster film={film} className="media-poster" />
                <figcaption className="media-tile-title">
                  {film.title}
                  {film.year != null && <span className="media-tile-year"> {film.year}</span>}
                  <span className="media-tile-line">{film.line}</span>
                </figcaption>
              </figure>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
