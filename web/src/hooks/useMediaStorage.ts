import { useCallback } from "react";

import type { MarkRef, MediaStorage, StoredItem } from "../api/mediaStorage";
import { storageStore } from "../sections/media/library";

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
  /** Around a change on the hub: a poll must not show what was there before it. */
  saving: <R>(request: Promise<R>) => Promise<R>;
}

/** The sizes, shared: a mark or a deletion in one list shows in all of them. */
export function useMediaStorage(): MediaStorageControls {
  const { loaded, failed, value } = storageStore.use();
  const markLocally = useCallback((ref: MarkRef, marked: boolean) => {
    const apply = (item: StoredItem): StoredItem => {
      if (item.id !== ref.id) return item;
      if (ref.season === null) return { ...item, marked };
      return { ...item, seasons: item.seasons.map((s) => (s.number === ref.season ? { ...s, marked } : s)) };
    };
    storageStore.change((old) => old && { ...old, items: old.items.map(apply) });
  }, []);
  return { loaded, failed, storage: value, reload: storageStore.reload, markLocally, saving: storageStore.write };
}
