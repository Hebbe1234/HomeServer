import { InfoNote } from "../../components/InfoNote";
import type { FilmEntry } from "../../components/media/filmEntries";
import { sectionHref } from "../../route";
import { usePageArea } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { useHidden } from "./filters";
import { useFilms, useStreaming } from "./library";
import { useFilmRows } from "./pageRows";
import { ListRow, Mini, plural } from "./rows";

interface Data {
  hidden: boolean;
  films: FilmEntry[];
  attribution: string;
  /** The film lists are out of date, and this row is the one to say it. */
  stale: boolean;
}

function Row({ data, short }: { data: Data; short?: boolean }) {
  if (data.hidden) return null;
  // An out of date report is left out altogether.
  return <ListRow title="Now streaming" films={data.films} attribution={data.attribution} stale={data.stale} short={short} />;
}

export default defineSection<Data>({
  use: () => {
    // On the Media page it belongs with the film lists and is not shown without them.
    const onMedia = usePageArea() === "media";
    const { films } = useFilms(onMedia);
    const { streaming, arrived } = useStreaming();
    const hidden = useHidden("movie");
    const present = arrived.length > 0 && (!onMedia || films !== null);
    const says = useFilmRows().saysStale("media-streaming");
    const stale = says && films?.stale === true;
    return {
      data: hidden || present ? { hidden, films: arrived, attribution: streaming?.attribution ?? "", stale } : null,
      relevant: !hidden && present,
      showWhenAlways: hidden,
    };
  },
  Mini: ({ data }: ViewProps<Data>) =>
    data.hidden ? null : (
      <Mini title="Now streaming" lines={[`${plural(data.films.length, "film")} from your watchlist`, `Newest: ${data.films[0]?.title}`]}>
        {/* The notice must be reachable wherever this data shows (docs/streaming-radar.md). */}
        <InfoNote text={data.attribution} />
        {/* The host adds no "Open" below a view with a button of its own. */}
        <a className="mini-open" href={sectionHref("media-streaming")} aria-label="Open Now streaming">
          Open
        </a>
      </Mini>
    ),
  Medium: ({ data }: ViewProps<Data>) => <Row data={data} short />,
  Full: ({ data }: ViewProps<Data>) => <Row data={data} />,
});
