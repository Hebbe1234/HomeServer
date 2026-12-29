import type { Films } from "../../api/films";
import { defineSection, type ViewProps } from "../types";
import { useHidden } from "./filters";
import { useFilms } from "./library";
import { useFilmRows } from "./pageRows";
import { MediaBox } from "./MediaBox";
import { FILMS_STALE, Mini, OUT_OF_DATE, plural } from "./rows";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

interface Data {
  hidden: boolean;
  films: Films | null;
  says: boolean;
}

const total = (films: Films) => films.monthly_counts.reduce((sum, m) => sum + m.count, 0);
const average = (films: Films) =>
  films.average_rating != null ? `average ${films.average_rating.toFixed(2)} of 5` : null;

/** This year in numbers. It is short, so the medium view is the whole of it. */
function YearInFilms({ data: { hidden, films, says } }: ViewProps<Data>) {
  if (hidden || !films) return null;
  const counts = new Map(films.monthly_counts.map((m) => [m.month, m.count]));
  const max = Math.max(1, ...counts.values());
  const rating = average(films);
  return (
    <MediaBox>
      {films.stale && says && <p className="source-stale">{FILMS_STALE}</p>}
      <div className="media-year">
        <p>
          {plural(total(films), "film")} in {films.year}
          {rating ? `, ${rating}` : ""}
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
    </MediaBox>
  );
}

export default defineSection<Data>({
  use: () => {
    const { films } = useFilms();
    const hidden = useHidden("movie");
    const says = useFilmRows().saysStale("media-year");
    return {
      data: hidden || films ? { hidden, films, says } : null,
      relevant: !hidden && films !== null,
      showWhenAlways: hidden,
    };
  },
  Mini: ({ data: { hidden, films } }: ViewProps<Data>) => {
    if (hidden || !films) return null;
    const rating = average(films);
    return (
      <Mini
        title="Year in films"
        lines={[
          `${plural(total(films), "film")} in ${films.year}`,
          rating && `A${rating.slice(1)}`,
          films.stale ? OUT_OF_DATE : null,
        ]}
      />
    );
  },
  Medium: YearInFilms,
  Full: YearInFilms,
});
