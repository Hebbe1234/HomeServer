import { useEffect, useState } from "react";

import { fetchDossier, type Dossier } from "../api/dossier";

/** The dossier of one event, or null while loading, on any error, or when eventId is null. */
export function useDossier(eventId: string | null): Dossier | null {
  const [state, setState] = useState<{ id: string; dossier: Dossier } | null>(
    null,
  );

  useEffect(() => {
    if (eventId === null) return;
    const controller = new AbortController();
    fetchDossier(eventId, controller.signal).then(
      (dossier) => {
        if (!controller.signal.aborted) setState({ id: eventId, dossier });
      },
      () => {},
    );
    return () => controller.abort();
  }, [eventId]);

  return eventId !== null && state?.id === eventId ? state.dossier : null;
}
