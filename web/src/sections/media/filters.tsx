// The finder's choices. The context exists only on the Media page: a row placed anywhere else never
// sees it and shows itself as it is.
import { createContext, useContext, useState } from "react";

import type { TypeFilter } from "../../components/media/MediaFilters";

export interface MediaFilter {
  query: string;
  setQuery: (query: string) => void;
  type: TypeFilter;
  setType: (type: TypeFilter) => void;
  genre: string | null;
  setGenre: (genre: string | null) => void;
}

export const MediaFilterContext = createContext<MediaFilter | null>(null);

export function useFilterState(): MediaFilter {
  const [query, setQuery] = useState("");
  const [type, setType] = useState<TypeFilter>("movie");
  const [genre, setGenre] = useState<string | null>(null);
  return { query, setQuery, type, setType, genre, setGenre };
}

/** Null away from the Media page. */
export function useMediaFilter(): MediaFilter | null {
  return useContext(MediaFilterContext);
}

/** The type chip only picks which rows show; a search or a genre turns the page into results. */
export function isFiltering({ query, genre }: MediaFilter): boolean {
  return query.trim() !== "" || genre !== null;
}

/** Whether the finder hides a row of this kind. */
export function useHidden(kind: "movie" | "series"): boolean {
  const filter = useMediaFilter();
  return filter !== null && (isFiltering(filter) || (filter.type !== "all" && filter.type !== kind));
}
