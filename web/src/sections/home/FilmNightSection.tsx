import type { ContrarianPick } from "../../api/contrarian";
import type { FilmNight } from "../../api/filmNight";
import type { StreamingNow } from "../../api/streaming";
import { contrarianLine } from "../../components/ContrarianCard";
import {
  FilmNightCard,
  filmNightPicks,
  showtime,
  visibleFilmNightText,
  visibleStreamingText,
} from "../../components/FilmNightCard";
import { InfoNote } from "../../components/InfoNote";
import { useContrarian } from "../../hooks/useContrarian";
import { useFilmNight } from "../../hooks/useFilmNight";
import { useStreamingNow } from "../../hooks/useStreamingNow";
import { sectionHref } from "../../route";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { some } from "./text";

interface Data {
  filmNight: FilmNight | null;
  streaming: StreamingNow | null;
  contrarian: ContrarianPick | null;
  now: Date;
}

function Card({ data }: ViewProps<Data>) {
  return (
    <FilmNightCard filmNight={data.filmNight} streaming={data.streaming} contrarian={data.contrarian} now={data.now} />
  );
}

/** The cinema match, else the shelf one, else the contrarian pick. */
function suggestion({ filmNight, contrarian, now }: Data): string | null {
  if (filmNight && visibleFilmNightText(filmNight, now) !== null) {
    const { cinema, shelf } = filmNightPicks(filmNight);
    if (cinema?.start) return `${cinema.title}: ${[showtime(cinema.start), cinema.venue].filter(Boolean).join(", ")}`;
    if (shelf) return `On your shelf: ${shelf.title}`;
  }
  return contrarianLine(contrarian);
}

function Mini({ data }: ViewProps<Data>) {
  const first = suggestion(data);
  const arrivals = visibleStreamingText(data.streaming, data.now) !== null ? data.streaming : null;
  return (
    <section className="mini-section" aria-label="Film night">
      <h2 className="mini-title">Film night</h2>
      {first && <p className="mini-line">{first}</p>}
      {arrivals && (
        <>
          <p className="mini-line">
            New:{" "}
            {some(
              arrivals.films.map((f) => f.title),
              1,
            )}
          </p>
          {/* The notice must be reachable wherever this data shows (docs/streaming-radar.md). */}
          <InfoNote text={arrivals.attribution} />
          {/* The host adds no "Open" below a view with a button of its own. */}
          <a className="mini-open" href={sectionHref("film-night")} aria-label="Open Film night">
            Open
          </a>
        </>
      )}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const filmNight = useFilmNight();
    const streaming = useStreamingNow();
    const contrarian = useContrarian();
    const now = useSectionNow();
    return {
      data: filmNight || streaming ? { filmNight, streaming, contrarian, now } : null,
      relevant: visibleFilmNightText(filmNight, now) !== null || visibleStreamingText(streaming, now) !== null,
    };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
