import { useEffect, useState } from "react";

import { fetchMedia, type MediaShelves } from "../api/media";

export interface MediaState {
  loaded: boolean;
  failed: boolean;
  /** Null when nothing is stored yet or the hub is unreachable. */
  media: MediaShelves | null;
}

export function useMedia(): MediaState {
  const [state, setState] = useState<MediaState>({ loaded: false, failed: false, media: null });
  useEffect(() => {
    const ctl = new AbortController();
    fetchMedia(ctl.signal).then(
      (media) => setState({ loaded: true, failed: false, media }),
      () => {
        if (!ctl.signal.aborted) setState({ loaded: true, failed: true, media: null });
      },
    );
    return () => ctl.abort();
  }, []);
  return state;
}
