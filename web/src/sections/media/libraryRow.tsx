// "Local movies" and "Local series": the same row of what is on the server.
import type { MediaItem } from "../../api/media";
import { MediaRow } from "../../components/media/MediaRow";
import { defineSection, type ViewProps } from "../types";
import { useTitleDialog } from "./dialogs";
import { useHidden } from "./filters";
import { useLocal, LIBRARY_STALE } from "./library";
import { MediaBox } from "./MediaBox";
import { FEW, Mini, MoreLink, OUT_OF_DATE, plural, Stale } from "./rows";

interface Data {
  /** The finder hides the row. */
  hidden: boolean;
  items: MediaItem[];
  jellyfinWeb: string | null | undefined;
  stale: boolean;
}

export function libraryRow(kind: "movie" | "series", title: string, noun: (n: number) => string) {
  function Row({ data, short }: { data: Data; short?: boolean }) {
    const { open, dialog } = useTitleDialog(data.jellyfinWeb);
    if (data.hidden) return null;
    return (
      <MediaBox>
        <Stale when={data.stale} text={LIBRARY_STALE} />
        <MediaRow title={title} items={short ? data.items.slice(0, FEW) : data.items} onOpen={open} />
        {short && <MoreLink>See all in Media</MoreLink>}
        {dialog}
      </MediaBox>
    );
  }

  return defineSection<Data>({
    use: () => {
      const { media, items } = useLocal(kind);
      const hidden = useHidden(kind);
      const data = { hidden, items, jellyfinWeb: media?.jellyfin_web, stale: media?.stale === true };
      return {
        data: hidden || items.length > 0 ? data : null,
        relevant: !hidden && items.length > 0,
        // Hidden by a search: nothing at all, also with "Always show".
        showWhenAlways: hidden,
      };
    },
    Mini: ({ data }: ViewProps<Data>) =>
      data.hidden ? null : (
        <Mini
          title={title}
          lines={[`${noun(data.items.length)} on the server`, `Newest: ${data.items[0]?.title}`, data.stale ? OUT_OF_DATE : null]}
        />
      ),
    Medium: ({ data }: ViewProps<Data>) => <Row data={data} short />,
    Full: ({ data }: ViewProps<Data>) => <Row data={data} />,
  });
}

export const films = (n: number) => plural(n, "film");
