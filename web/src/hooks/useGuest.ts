import { useEffect, useState } from "react";

import { fetchGuestMode } from "../api/guestMode";
import { isPrivateCard } from "../sensitivity";

/**
 * Guest mode for the topic pages. Fails closed: guest is treated as ON until the hub
 * answers, and stays ON when the request fails, so private cards never flash up.
 */
export function useGuest(): { guestOn: boolean; shown: (id: string) => boolean } {
  const [guestOn, setGuestOn] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    fetchGuestMode(controller.signal).then(
      (guest) => setGuestOn(guest.active),
      () => {},
    );
    return () => controller.abort();
  }, []);
  return { guestOn, shown: (id) => !(guestOn && isPrivateCard(id)) };
}
