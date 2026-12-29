import { useCallback, useState } from "react";

import {
  fetchTrip,
  fetchTrips,
  fetchTripWeather,
  type Trip,
  type TripDetail,
  type TripWeather,
} from "../../api/trips";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useCopies } from "../home/copies";
import { shared } from "../shared";

export const TRIPS_POLL_MS = 5 * 60_000; // trips change when the owner edits them, the forecast twice a day

/** The id every trip section shares: an action in one makes every copy load again. */
export const TRIPS_ID = "trips-changed";

export const tripsRequest = shared<Trip[]>(() => fetchTrips());

export function countdown(trip: Trip): string {
  const n = trip.days_until;
  if (trip.status === "under_way") return "under way";
  if (trip.status === "done") return "done";
  if (n === 0) return "today";
  if (n === 1) return "tomorrow";
  return `in ${n} days`;
}

export function dates(trip: Trip): string {
  return `${trip.start_date} to ${trip.end_date}`;
}

export interface Chosen {
  /** Trips that are not over, the next one first. */
  active: Trip[];
  /** The trip this copy shows: the picked one, else the next. */
  trip: Trip | null;
  pick: (id: number) => void;
  /** The owner has picked a trip in this copy: its picker stays drawn while that one loads. */
  picked: boolean;
  /** Every trip, past ones too. */
  all: Trip[];
  /** Call after adding, changing or removing something. */
  changed: () => void;
  /** Refetch of the list, for the copies to share. */
  refetch: () => void;
}

/** The trip list, and which trip this copy of a section is about. null until the hub has answered. */
export function useChosenTrip(): Chosen | null {
  const { value, refetch } = usePolledWithRefetch(tripsRequest.load, TRIPS_POLL_MS);
  const [picked, setPicked] = useState<number | null>(null);
  const tell = useCopies(TRIPS_ID, refetch);
  const changed = () => {
    tripsRequest.forget();
    tell();
  };
  if (value === null) return null;
  const active = value.filter((t) => t.status !== "done");
  const trip = active.find((t) => t.id === picked) ?? active[0] ?? null;
  return { active, trip, pick: setPicked, picked: picked !== null, all: value, changed, refetch };
}

/** The detail of one trip, kept for the id it was asked for. */
export function useTripDetail(id: number | null): { detail: TripDetail | null; changed: () => void } {
  const load = useCallback(
    (signal: AbortSignal): Promise<TripDetail | null> => (id === null ? Promise.resolve(null) : fetchTrip(id, signal)),
    [id],
  );
  const { value, refetch } = usePolledWithRefetch(load, TRIPS_POLL_MS);
  const tell = useCopies(TRIPS_ID, refetch);
  const changed = () => {
    tripsRequest.forget();
    tell();
  };
  return { detail: value !== null && value.id === id ? value : null, changed };
}

/** The forecast of one trip; null while there is none (also when the hub cannot say: then `failed`). */
export function useTripWeather(id: number | null): { weather: TripWeather | null; failed: boolean } {
  const [failedId, setFailedId] = useState<number | null>(null);
  const load = useCallback(
    (signal: AbortSignal): Promise<TripWeather | null> =>
      id === null
        ? Promise.resolve(null)
        : fetchTripWeather(id, signal).then(
            (weather) => {
              setFailedId(null);
              return weather;
            },
            (error: unknown) => {
              if (!signal.aborted) setFailedId(id);
              throw error;
            },
          ),
    [id],
  );
  const { value } = usePolledWithRefetch(load, TRIPS_POLL_MS);
  const weather = value !== null && value.trip_id === id ? value : null;
  return { weather, failed: weather === null && id !== null && failedId === id };
}
