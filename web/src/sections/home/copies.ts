import { useCallback, useEffect, useRef } from "react";

import { useAnswered } from "../answered";

let actions = 0;

/** Every copy of a section polls for itself: after an action in one, all of them ask again at once. */
export function useCopies(sectionId: string, refetch: () => void): () => void {
  const [done, add] = useAnswered(sectionId);
  const seen = useRef(done.size);
  useEffect(() => {
    if (seen.current === done.size) return;
    seen.current = done.size;
    refetch();
  }, [done, refetch]);
  return useCallback(() => add(String(++actions)), [add]);
}
