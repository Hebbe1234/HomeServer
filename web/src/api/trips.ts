// Types mirror the hub's /trips REST API (src/homeserver/api/trips.py). Dates are plain YYYY-MM-DD.

export interface Trip {
  id: number;
  name: string;
  destination: string;
  start_date: string;
  end_date: string;
  note: string | null;
  days_until: number;
  status: "upcoming" | "under_way" | "done";
  packed: number;
  pack_total: number;
}

export interface Booking {
  id: number;
  kind: string;
  title: string;
  reference: string | null;
  starts_at: string | null;
  note: string | null;
}

export interface PackItem {
  id: number;
  text: string;
  packed: boolean;
  position: number;
}

export interface TripDetail extends Trip {
  bookings: Booking[];
  pack: PackItem[];
}

export interface TripDay {
  day: string;
  available: boolean;
  temp_min: number | null;
  temp_max: number | null;
  precipitation_mm: number | null;
  weather_code: number | null;
}

export interface TripWeather {
  trip_id: number;
  destination: string;
  days: TripDay[];
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

function send(method: string, body?: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  };
}

const TIMEOUT_MS = 15_000;

export const fetchTrips = (signal?: AbortSignal) => {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  return call<Trip[]>("/trips", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
};
export const fetchTrip = (id: number, signal?: AbortSignal) => call<TripDetail>(`/trips/${id}`, { signal });
export const fetchTripWeather = (id: number, signal?: AbortSignal) =>
  call<TripWeather>(`/trips/${id}/weather`, { signal });
export const addTrip = (t: { name: string; destination: string; start_date: string; end_date: string }) =>
  call<Trip>("/trips", send("POST", t));
export const addBooking = (id: number, b: { kind: string; title: string; starts_at?: string }) =>
  call<Booking>(`/trips/${id}/bookings`, send("POST", b));
export const deleteBooking = (id: number, bid: number) => call<void>(`/trips/${id}/bookings/${bid}`, send("DELETE"));
export const addPackItem = (id: number, text: string) => call<PackItem>(`/trips/${id}/pack`, send("POST", { text }));
export const setPacked = (id: number, itemId: number, packed: boolean) =>
  call<PackItem>(`/trips/${id}/pack/${itemId}`, send("PATCH", { packed }));
export const deletePackItem = (id: number, itemId: number) => call<void>(`/trips/${id}/pack/${itemId}`, send("DELETE"));
