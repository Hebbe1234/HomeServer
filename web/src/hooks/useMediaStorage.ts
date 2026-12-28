import { useCallback, useEffect, useState } from "react";

import { fetchMediaStorage, type MediaStorage } from "../api/mediaStorage";

export interface MediaStorageState {
  loaded: boolean;
  failed: boolean;
  /** Null when nothing is stored yet or the hub is unreachable. */
  storage: MediaStorage | null;
}

export interface MediaStorageControls extends MediaStorageState {
  reload: () => void;
  /** Show a mark at once; the caller saves it. */
  markLocally: (id: string, marked: boolean) => void;
}

export function useMediaStorage(): MediaStorageControls {
  const [state, setState] = useState<MediaStorageState>({ loaded: false, failed: false, storage: null });
  const [version, setVersion] = useState(0);
  useEffect(() => {
    const ctl = new AbortController();
    fetchMediaStorage(ctl.signal).then(
      (storage) => setState({ loaded: true, failed: false, storage }),
      () => {
        if (!ctl.signal.aborted) setState({ loaded: true, failed: true, storage: null });
      },
    );
    return () => ctl.abort();
  }, [version]);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const markLocally = useCallback((id: string, marked: boolean) => {
    setState((old) =>
      old.storage
        ? { ...old, storage: { ...old.storage, items: old.storage.items.map((i) => (i.id === id ? { ...i, marked } : i)) } }
        : old,
    );
  }, []);
  return { ...state, reload, markLocally };
}
