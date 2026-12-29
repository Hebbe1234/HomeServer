import type { FilmEntry } from "../../components/media/filmEntries";
import { defineSection, type ViewProps } from "../types";
import { useHidden } from "./filters";
import { useFilms } from "./library";
import { ListRow, Mini, plural } from "./rows";

interface Data {
  hidden: boolean;
  films: FilmEntry[];
  stale: boolean;
}

function Row({ data, short }: { data: Data; short?: boolean }) {
  if (data.hidden) return null;
  return <ListRow title={`Watchlist (${data.films.length})`} films={data.films} stale={data.stale} short={short} />;
}

export default defineSection<Data>({
  use: () => {
    const { films, watchlist } = useFilms();
    const hidden = useHidden("movie");
    return {
      data: hidden || watchlist.length > 0 ? { hidden, films: watchlist, stale: films?.stale === true } : null,
      relevant: !hidden && watchlist.length > 0,
      showWhenAlways: hidden,
    };
  },
  Mini: ({ data }: ViewProps<Data>) =>
    data.hidden ? null : (
      // The hub sends the watchlist newest first.
      <Mini title="Watchlist" lines={[plural(data.films.length, "film"), `Last added: ${data.films[0]?.title}`]} />
    ),
  Medium: ({ data }: ViewProps<Data>) => <Row data={data} short />,
  Full: ({ data }: ViewProps<Data>) => <Row data={data} />,
});
