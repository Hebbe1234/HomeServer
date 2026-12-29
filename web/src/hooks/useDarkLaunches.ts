import { useEffect, useState } from "react";

import { fetchDarkLaunches, type DarkLaunches } from "../api/darkLaunches";

/** The built-but-not-running list, asked once; null until it arrives (or with an old hub). */
export function useDarkLaunches(): DarkLaunches | null {
  const [data, setData] = useState<DarkLaunches | null>(null);

  useEffect(() => {
    const c = new AbortController();
    fetchDarkLaunches(c.signal).then(setData, () => {
      // Not available (old hub): the section stays hidden.
    });
    return () => c.abort();
  }, []);

  return data;
}
