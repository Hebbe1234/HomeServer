import { useMemo } from "react";

import type { MediaShelves } from "../../api/media";
import { InfoNote } from "../../components/InfoNote";
import { FilmRow } from "../../components/media/FilmRow";
import type { FilmEntry } from "../../components/media/filmEntries";
import { MediaFilters } from "../../components/media/MediaFilters";
import { MediaRow } from "../../components/media/MediaRow";
import { sectionHref } from "../../route";
import { useSectionGuest } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { useListDialog, useTitleDialog } from "./dialogs";
import { isFiltering, useFilterState, useMediaFilter } from "./filters";
import { useFilms, useMedia, useSeries, useStreaming } from "./library";
import { MediaBox, useOnMediaPages } from "./MediaBox";
import { Mini, plural } from "./rows";

interface Data {
  /** The lists may be shown: the viewer is known not to be a guest. */
  lists: boolean;
  media: MediaShelves | null;
  watchlist: FilmEntry[];
  diary: FilmEntry[];
  arrived: FilmEntry[];
  attribution: string;
  series: { title: string; entries: FilmEntry[] }[];
}

/** Search, type and genre, and the results while a search or a genre is chosen. */
function Finder({ data }: ViewProps<Data>) {
  const { media, watchlist, diary, arrived, series: seriesLists } = data;
  const onMedia = useOnMediaPages();
  // On the Media page the choices are the page's, so the rows can follow them.
  const own = useFilterState();
  const filter = useMediaFilter() ?? own;
  const { query, type, genre } = filter;
  const titleDialog = useTitleDialog(media?.jellyfin_web);
  const listDialog = useListDialog();

  const needle = query.trim().toLowerCase();
  const filtering = isFiltering(filter);
  const showSeries = type !== "movie";
  const results = (media?.items ?? []).filter(
    (i) =>
      (needle === "" || i.title.toLowerCase().includes(needle)) &&
      (type === "all" || i.kind === type) &&
      (genre === null || i.genres.includes(genre)),
  );
  const genreNames = useMemo(
    () =>
      [...new Set([...(media?.items ?? []), ...watchlist, ...arrived].flatMap((i) => i.genres))].sort((a, b) =>
        a.localeCompare(b),
      ),
    [media, watchlist, arrived],
  );

  // The film lists under the same filters. Series have no place among them.
  const matching = (list: FilmEntry[]) =>
    !filtering || type === "series"
      ? []
      : list.filter((f) => f.title.toLowerCase().includes(needle) && (genre === null || f.genres.includes(genre)));
  const foundStreaming = matching(arrived);
  const foundWatchlist = matching(watchlist);
  const foundWatched = matching(diary);
  // Simkl sends no genres, so a genre filter leaves the series lists out.
  const foundSeries = (!filtering || !showSeries || genre !== null ? [] : seriesLists)
    .map((row) => ({ ...row, entries: row.entries.filter((s) => s.title.toLowerCase().includes(needle)) }))
    .filter((row) => row.entries.length > 0);
  const found =
    results.length +
    foundStreaming.length +
    foundWatchlist.length +
    foundWatched.length +
    foundSeries.reduce((n, row) => n + row.entries.length, 0);

  return (
    <MediaBox>
      <MediaFilters
        query={query}
        onQuery={filter.setQuery}
        type={type}
        onType={filter.setType}
        genres={genreNames}
        genre={genre}
        onGenre={filter.setGenre}
      />
      {filtering && (
        <>
          {results.length > 0 && <MediaRow title="Results" items={results} onOpen={titleDialog.open} wrap />}
          {foundStreaming.length > 0 && (
            <>
              <FilmRow title="Now streaming" films={foundStreaming} onOpen={listDialog.open} wrap />
              {!onMedia && <InfoNote text={data.attribution} />}
            </>
          )}
          {foundWatchlist.length > 0 && (
            <FilmRow title={`Watchlist (${foundWatchlist.length})`} films={foundWatchlist} onOpen={listDialog.open} wrap />
          )}
          {foundWatched.length > 0 && <FilmRow title="Recently watched" films={foundWatched} onOpen={listDialog.open} wrap />}
          {foundSeries.map((row) => (
            <FilmRow key={row.title} title={row.title} films={row.entries} onOpen={listDialog.open} wrap />
          ))}
          {found === 0 && <p className="empty">Nothing matches these filters.</p>}
        </>
      )}
      {titleDialog.dialog}
      {data.lists && listDialog.dialog}
    </MediaBox>
  );
}

export default defineSection<Data>({
  use: () => {
    const { known, guestOn } = useSectionGuest();
    const lists = known && !guestOn;
    const { media } = useMedia();
    const { films, watchlist, diary } = useFilms(lists);
    const { streaming, arrived } = useStreaming(lists);
    const { rows: series } = useSeries(lists);
    const any = media !== null || films !== null || series.length > 0;
    return {
      data: any
        ? {
            lists,
            media,
            watchlist,
            diary,
            arrived: films ? arrived : [],
            attribution: streaming?.attribution ?? "",
            series,
          }
        : null,
      relevant: any,
    };
  },
  Mini: ({ data: { media, watchlist } }: ViewProps<Data>) => {
    const items = media?.items ?? [];
    const films = items.filter((i) => i.kind === "movie").length;
    return (
      <Mini
        title="Media search"
        lines={[
          media ? `${plural(films, "film")} and ${items.length - films} series on the server` : null,
          watchlist.length > 0 ? `${plural(watchlist.length, "film")} on your watchlist` : null,
        ]}
      >
        <a className="mini-open" href={sectionHref("media-finder")}>
          Search media
        </a>
      </Mini>
    );
  },
  Medium: Finder,
  Full: Finder,
});
