import { FilmRow } from "../../components/media/FilmRow";
import type { FilmEntry } from "../../components/media/filmEntries";
import { defineSection, type ViewProps } from "../types";
import { useListDialog } from "./dialogs";
import { useHidden } from "./filters";
import { useSeries } from "./library";
import { MediaBox } from "./MediaBox";
import { FEW, Mini, MoreLink } from "./rows";

interface Data {
  hidden: boolean;
  rows: { title: string; entries: FilmEntry[] }[];
}

/** The main column shows the first two lists (watching and the watchlist, when they have any). */
const FIRST_ROWS = 2;

function Rows({ data, short }: { data: Data; short?: boolean }) {
  const { open, dialog } = useListDialog();
  if (data.hidden) return null;
  return (
    <MediaBox>
      {(short ? data.rows.slice(0, FIRST_ROWS) : data.rows).map((row) => (
        <FilmRow key={row.title} title={row.title} films={short ? row.entries.slice(0, FEW) : row.entries} onOpen={open} />
      ))}
      {short && <MoreLink>See all series lists in Media</MoreLink>}
      {dialog}
    </MediaBox>
  );
}

export default defineSection<Data>({
  use: () => {
    const { rows } = useSeries();
    const hidden = useHidden("series");
    return {
      data: hidden || rows.length > 0 ? { hidden, rows } : null,
      relevant: !hidden && rows.length > 0,
      showWhenAlways: hidden,
    };
  },
  Mini: ({ data }: ViewProps<Data>) =>
    data.hidden ? null : (
      <Mini title="Series lists" lines={data.rows.slice(0, 3).map((r) => `${r.title}: ${r.entries.length}`)} />
    ),
  Medium: ({ data }: ViewProps<Data>) => <Rows data={data} short />,
  Full: ({ data }: ViewProps<Data>) => <Rows data={data} />,
});
