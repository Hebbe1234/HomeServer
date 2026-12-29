import { useState } from "react";

import { addToRadarr } from "../../api/films";
import { InfoNote } from "../InfoNote";
import { FilmPoster } from "./FilmRow";
import { STREAMING_ATTRIBUTION, type FilmEntry } from "./filmEntries";
import { MediaSheet } from "./MediaSheet";
import { Credits, length, useDetails } from "./TitleDetails";

const SERVICE_NAMES: Record<string, string> = { "Disney Plus": "Disney+", DRTV: "DR TV" };

/** Detail sheet for a film from the lists: where it is, its links and, when useful, Add to Radarr. */
export function FilmDialog({
  film,
  added,
  onAdded,
  onClose,
}: {
  film: FilmEntry;
  added: boolean;
  onAdded: (link: string) => void;
  onClose: () => void;
}) {
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const details = useDetails(film.tmdbId, film.series ? "series" : "movie");

  function add() {
    setAdding(true);
    setError(null);
    addToRadarr(film.link).then(
      () => {
        onAdded(film.link);
        setAdding(false);
      },
      (e: unknown) => {
        setAdding(false);
        setError(e instanceof Error ? e.message : "could not add");
      },
    );
  }

  return (
    <MediaSheet label={film.title} onClose={onClose}>
      <FilmPoster film={film} className="media-dialog-poster" />
      <h2 className="media-dialog-title">{film.title}</h2>
      {film.year != null && <p className="media-dialog-facts">{film.year}</p>}
      {details && (details.runtime_min !== null || details.rating !== null) && (
        <p className="media-dialog-facts">
          {[length(details.runtime_min), details.rating !== null ? `★ ${details.rating.toFixed(1)}` : null]
            .filter(Boolean)
            .join(" · ")}
        </p>
      )}
      {film.genres.length > 0 && <p className="media-dialog-genres">{film.genres.join(", ")}</p>}
      {details?.overview && <p className="media-dialog-overview">{details.overview}</p>}
      <Credits details={details} series={film.series ?? false} />
      {film.details.map((d) => (
        <p key={d} className="media-dialog-overview">
          {d}
        </p>
      ))}
      {film.watch && film.watch.length > 0 && (
        <p className="media-dialog-actions">
          <span>Watch on</span>
          {film.watch.map((w) => {
            const name = SERVICE_NAMES[w.service] ?? w.service;
            return (
              <a key={w.service} className="media-chip" href={w.url} target="_blank" rel="noreferrer">
                {w.direct ? name : `Search ${name}`}
              </a>
            );
          })}
        </p>
      )}
      {film.radar && <InfoNote text={STREAMING_ATTRIBUTION} />}
      <p className="media-dialog-actions">
        {film.canAdd && !added && (
          <button type="button" className="media-chip" onClick={add} disabled={adding}>
            {adding ? "Adding…" : "Add to Radarr"}
          </button>
        )}
        {film.canAdd && added && <span>Added to Radarr</span>}
        {film.link && (
          <a href={film.link} target="_blank" rel="noreferrer">
            {film.series ? "IMDb" : "Letterboxd"}
          </a>
        )}
      </p>
      {error && <p role="alert">Not added: {error}</p>}
    </MediaSheet>
  );
}
