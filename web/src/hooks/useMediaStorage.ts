import { useEffect, useState } from "react";

import { fetchMediaStorage, type MediaStorage } from "../api/mediaStorage";

export interface MediaStorageState {
  loaded: boolean;
  failed: boolean;
  /** Null when nothing is stored yet or the hub is unreachable. */
  storage: MediaStorage | null;
}

export function useMediaStorage(): MediaStorageState {
  const [state, setState] = useState<MediaStorageState>({ loaded: false, failed: false, storage: null });
  useEffect(() => {
    const ctl = new AbortController();
    fetchMediaStorage(ctl.signal).then(
      (storage) => setState({ loaded: true, failed: false, storage }),
      () => {
        if (!ctl.signal.aborted) setState({ loaded: true, failed: true, storage: null });
      },
    );
    return () => ctl.abort();
  }, []);
  return state;
}
