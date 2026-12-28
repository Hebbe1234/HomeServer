import { useCallback, useEffect, useState } from "react";

import { fetchMediaStorage, type MarkRef, type MediaStorage, type StoredItem } from "../api/mediaStorage";

export interface MediaStorageState {
  loaded: boolean;
  failed: boolean;
  /** Null when nothing is stored yet or the hub is unreachable. */
  storage: MediaStorage | null;
}

export interface MediaStorageControls extends MediaStorageState {
  reload: () => void;
  /** Show a mark at once; the caller saves it. */
  markLocally: (ref: MarkRef, marked: boolean) => void;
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
  const markLocally = useCallback((ref: MarkRef, marked: boolean) => {
    const apply = (item: StoredItem): StoredItem => {
      if (item.id !== ref.id) return item;
      if (ref.season === null) return { ...item, marked };
      return { ...item, seasons: item.seasons.map((s) => (s.number === ref.season ? { ...s, marked } : s)) };
    };
    setState((old) =>
      old.storage ? { ...old, storage: { ...old.storage, items: old.storage.items.map(apply) } } : old,
    );
  }, []);
  return { ...state, reload, markLocally };
}
