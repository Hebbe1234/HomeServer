import { useEffect, useState } from "react";

import { fetchDetails, type TitleDetails } from "../../api/films";
import { InfoNote } from "../InfoNote";

/** TMDB's details of a title; null until they arrive, or for good when there are none. */
export function useDetails(tmdbId: number | null | undefined, kind: "movie" | "series") {
  const key = `${kind}:${tmdbId}`;
  const [fetched, setFetched] = useState<{ key: string; details: TitleDetails | null } | null>(null);
  useEffect(() => {
    if (tmdbId === null || tmdbId === undefined) return;
    const controller = new AbortController();
    // A bonus: a failure just leaves them out.
    fetchDetails(tmdbId, kind, controller.signal).then(
      (details) => setFetched({ key: `${kind}:${tmdbId}`, details }),
      () => {},
    );
    return () => controller.abort();
  }, [tmdbId, kind]);
  // Never show the previous title's details.
  return fetched?.key === key ? fetched.details : null;
}

export function length(min: number | null): string | null {
  if (min === null || min <= 0) return null;
  return min >= 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min} min`;
}

/** Director and main cast, with the credit TMDB asks for. */
export function Credits({ details, series }: { details: TitleDetails | null; series?: boolean }) {
  if (!details) return null;
  return (
    <>
      {details.directors.length > 0 && (
        <p className="media-dialog-overview">
          {series ? "Created by" : "Directed by"} {details.directors.join(", ")}
        </p>
      )}
      {details.cast.length > 0 && <p className="media-dialog-overview">With {details.cast.join(", ")}</p>}
      <InfoNote text="Details from TMDB, which does not endorse or certify this product." />
    </>
  );
}
