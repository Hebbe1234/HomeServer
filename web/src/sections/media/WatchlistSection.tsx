import { STREAMING_ATTRIBUTION, type FilmEntry } from "../../components/media/filmEntries";
import { defineSection, type ViewProps } from "../types";
import { useHidden } from "./filters";
import { useFilms } from "./library";
import { useFilmRows } from "./pageRows";
import { ListRow, Mini, OUT_OF_DATE, plural } from "./rows";

interface Data {
  hidden: boolean;
  films: FilmEntry[];
  stale: boolean;
  says: boolean;
  attribution: string | undefined;
}

function Row({ data, short }: { data: Data; short?: boolean }) {
  if (data.hidden) return null;
  return (
    <ListRow
      title={`Watchlist (${data.films.length})`}
      films={data.films}
      stale={data.stale && data.says}
      attribution={data.attribution}
      short={short}
    />
  );
}

export default defineSection<Data>({
  use: () => {
    const { films, watchlist } = useFilms();
    const hidden = useHidden("movie");
    const rows = useFilmRows();
    const data = {
      hidden,
      films: watchlist,
      stale: films?.stale === true,
      says: rows.saysStale("media-watchlist"),
      // Once on the Media page is enough, and the streaming row has it there.
      attribution: rows.shows("media-streaming") ? undefined : STREAMING_ATTRIBUTION,
    };
    return {
      data: hidden || watchlist.length > 0 ? data : null,
      relevant: !hidden && watchlist.length > 0,
      showWhenAlways: hidden,
    };
  },
  Mini: ({ data }: ViewProps<Data>) =>
    data.hidden ? null : (
      // The hub sends the watchlist newest first.
      <Mini
        title="Watchlist"
        lines={[plural(data.films.length, "film"), `Last added: ${data.films[0]?.title}`, data.stale ? OUT_OF_DATE : null]}
      />
    ),
  Medium: ({ data }: ViewProps<Data>) => <Row data={data} short />,
  Full: ({ data }: ViewProps<Data>) => <Row data={data} />,
});
