import { useId } from "react";

import { useRoute } from "../../route";
import type { Chosen } from "./useTrips";

/**
 * Asks which trip, once there is more than one and the section is not on the Trips page (where it
 * is about the next trip, as it always was).
 */
export function TripPicker({ chosen }: { chosen: Chosen }) {
  const id = useId();
  const route = useRoute();
  const own = route.kind === "source" && route.id === "trips";
  if (own || chosen.active.length < 2 || !chosen.trip) return null;
  return (
    <p className="trip-picker">
      <label htmlFor={`${id}-trip`}>Trip </label>
      <select id={`${id}-trip`} value={chosen.trip.id} onChange={(e) => chosen.pick(Number(e.target.value))}>
        {chosen.active.map((t) => (
          <option key={t.id} value={t.id}>
            {t.name}
          </option>
        ))}
      </select>
    </p>
  );
}
