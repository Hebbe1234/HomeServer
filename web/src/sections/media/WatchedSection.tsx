import type { FilmEntry } from "../../components/media/filmEntries";
import { defineSection, type ViewProps } from "../types";
import { useHidden } from "./filters";
import { useFilms } from "./library";
import { useFilmRows } from "./pageRows";
import { ListRow, Mini, OUT_OF_DATE } from "./rows";

interface Data {
  hidden: boolean;
  films: FilmEntry[];
  stale: boolean;
  says: boolean;
}

function Row({ data, short }: { data: Data; short?: boolean }) {
  if (data.hidden) return null;
  return <ListRow title="Recently watched" films={data.films} stale={data.stale && data.says} short={short} />;
}

export default defineSection<Data>({
  use: () => {
    const { films, diary } = useFilms();
    const hidden = useHidden("movie");
    const says = useFilmRows().saysStale("media-watched");
    return {
      data: hidden || diary.length > 0 ? { hidden, films: diary, stale: films?.stale === true, says } : null,
      relevant: !hidden && diary.length > 0,
      showWhenAlways: hidden,
    };
  },
  Mini: ({ data }: ViewProps<Data>) =>
    data.hidden ? null : (
      <Mini
        title="Recently watched"
        lines={[`Latest: ${data.films[0]?.title}`, data.films[0]?.line ?? null, data.stale ? OUT_OF_DATE : null]}
      />
    ),
  Medium: ({ data }: ViewProps<Data>) => <Row data={data} short />,
  Full: ({ data }: ViewProps<Data>) => <Row data={data} />,
});
