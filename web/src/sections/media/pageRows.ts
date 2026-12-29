// What the Media page says once, in one of its film rows: that the lists are old, and who the
// streaming data comes from. A row placed anywhere else says both itself.
import { placementsIn, useLayoutContext } from "../../hooks/useLayout";
import { usePageArea } from "../PageData";
import { useFilms, useStreaming } from "./library";

export type FilmRowId = "media-streaming" | "media-watchlist" | "media-year" | "media-watched" | "media-contrarian";

export function useFilmRows() {
  const onMedia = usePageArea() === "media";
  const { doc } = useLayoutContext();
  // Away from the Media page nothing is asked for here.
  const { films, watchlist, diary } = useFilms(onMedia);
  const { arrived } = useStreaming(onMedia);
  const has: Record<string, boolean> = {
    "media-streaming": films !== null && arrived.length > 0,
    "media-watchlist": watchlist.length > 0,
    "media-year": films !== null,
    "media-watched": diary.length > 0,
  };
  const rows = onMedia ? placementsIn(doc, "media").map((p) => p.section).filter((id) => has[id]) : [];
  return {
    /** Whether this row is the one to say that the film lists are out of date. */
    saysStale: (id: FilmRowId) => !onMedia || rows[0] === id,
    /** Whether one of these rows is on the page, with its own notice about the streaming data. */
    shows: (...ids: FilmRowId[]) => ids.some((id) => rows.includes(id)),
  };
}
