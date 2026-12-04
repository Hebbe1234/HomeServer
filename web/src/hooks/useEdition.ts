import { useEffect, useState } from "react";

import { fetchEdition, type Edition } from "../api/edition";

export interface EditionState {
  /** True once the hub has answered (or failed). */
  loaded: boolean;
  failed: boolean;
  /** Null when disabled, not built yet or the hub is unreachable. */
  edition: Edition | null;
}

/** Today's edition, fetched once: it is frozen at 06:30 and nothing refreshes during the day. */
export function useEdition(): EditionState {
  const [state, setState] = useState<EditionState>({ loaded: false, failed: false, edition: null });
  useEffect(() => {
    const ctl = new AbortController();
    fetchEdition(ctl.signal).then(
      (edition) => setState({ loaded: true, failed: false, edition }),
      () => {
        if (!ctl.signal.aborted) setState({ loaded: true, failed: true, edition: null });
      },
    );
    return () => ctl.abort();
  }, []);
  return state;
}
