import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";

import {
  addBooking,
  addPackItem,
  addTrip,
  deleteBooking,
  deletePackItem,
  fetchTrip,
  fetchTrips,
  fetchTripWeather,
  setPacked,
  type Trip,
  type TripDetail,
  type TripWeather,
} from "../api/trips";
import { SourcePage } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";
import { conditionWord } from "../weather";

const FORECAST_DAYS = 15;

export function countdown(trip: Trip): string {
  const n = trip.days_until;
  if (trip.status === "under_way") return "under way";
  if (trip.status === "done") return "done";
  if (n === 0) return "today";
  if (n === 1) return "tomorrow";
  return `in ${n} days`;
}

function dates(trip: Trip): string {
  return `${trip.start_date} to ${trip.end_date}`;
}

function NewTripForm({ onAdded }: { onAdded: () => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [destination, setDestination] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [failed, setFailed] = useState(false);

  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)}>
        New trip
      </button>
    );
  }
  const submit = (e: FormEvent) => {
    e.preventDefault();
    addTrip({ name, destination, start_date: start, end_date: end }).then(
      () => {
        setOpen(false);
        setName("");
        setDestination("");
        setStart("");
        setEnd("");
        onAdded();
      },
      () => setFailed(true),
    );
  };
  return (
    <form className="trip-form" onSubmit={submit}>
      <input aria-label="Trip name" value={name} onChange={(e) => setName(e.target.value)} required />
      <input aria-label="Destination" value={destination} onChange={(e) => setDestination(e.target.value)} required />
      <input aria-label="Start date" type="date" value={start} onChange={(e) => setStart(e.target.value)} required />
      <input aria-label="End date" type="date" value={end} onChange={(e) => setEnd(e.target.value)} required />
      <button type="submit">Add trip</button>
      {failed && <p role="alert">Could not add the trip.</p>}
    </form>
  );
}

function Bookings({ trip, reload }: { trip: TripDetail; reload: () => void }) {
  const [kind, setKind] = useState("flight");
  const [title, setTitle] = useState("");
  const [at, setAt] = useState("");
  const sorted = [...trip.bookings].sort((a, b) => (a.starts_at ?? "9999").localeCompare(b.starts_at ?? "9999"));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    addBooking(trip.id, { kind, title, starts_at: at || undefined }).then(() => {
      setTitle("");
      setAt("");
      reload();
    }, () => undefined);
  };
  return (
    <section aria-label="Bookings">
      <h2>Bookings</h2>
      <ul className="trip-bookings">
        {sorted.map((b) => (
          <li key={b.id} data-testid="booking">
            <span>{b.starts_at ? b.starts_at.slice(0, 16).replace("T", " ") : "undated"}</span>{" "}
            <strong>{b.title}</strong> ({b.kind}
            {b.reference ? `, ${b.reference}` : ""}){" "}
            <button type="button" aria-label={`Remove ${b.title}`} onClick={() => deleteBooking(trip.id, b.id).then(reload, () => undefined)}>
              Remove
            </button>
          </li>
        ))}
      </ul>
      <form className="trip-form" onSubmit={submit}>
        <input aria-label="Booking kind" value={kind} onChange={(e) => setKind(e.target.value)} required />
        <input aria-label="Booking title" value={title} onChange={(e) => setTitle(e.target.value)} required />
        <input aria-label="Booking time" type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} />
        <button type="submit">Add booking</button>
      </form>
    </section>
  );
}

function Weather({ weather }: { weather: TripWeather | null }) {
  if (weather === null) return null;
  return (
    <section aria-label="Weather">
      <h2>Weather</h2>
      <ul className="trip-weather">
        {weather.days.map((d) => (
          <li key={d.day}>
            {d.day}{" "}
            {d.available && d.temp_min !== null && d.temp_max !== null
              ? `${Math.round(d.temp_min)}° to ${Math.round(d.temp_max)}°${d.weather_code !== null ? `, ${conditionWord(d.weather_code)}` : ""}`
              : "no forecast yet"}
          </li>
        ))}
      </ul>
      {weather.days.some((d) => !d.available) && (
        <p className="empty">Forecast opens {FORECAST_DAYS} days before each day.</p>
      )}
    </section>
  );
}

function Packing({ trip, reload }: { trip: TripDetail; reload: () => void }) {
  const [text, setText] = useState("");
  const packed = trip.pack.filter((i) => i.packed).length;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    addPackItem(trip.id, text).then(() => {
      setText("");
      reload();
    }, () => undefined);
  };
  return (
    <section aria-label="Packing">
      <h2>Packing</h2>
      <p>
        {packed} of {trip.pack.length} packed
      </p>
      <ul className="trip-pack">
        {trip.pack.map((i) => (
          <li key={i.id}>
            <label>
              <input
                type="checkbox"
                checked={i.packed}
                onChange={() => setPacked(trip.id, i.id, !i.packed).then(reload, () => undefined)}
              />{" "}
              {i.text}
            </label>{" "}
            <button type="button" aria-label={`Remove ${i.text}`} onClick={() => deletePackItem(trip.id, i.id).then(reload, () => undefined)}>
              Remove
            </button>
          </li>
        ))}
      </ul>
      <form className="trip-form" onSubmit={submit}>
        <input aria-label="New packing item" value={text} onChange={(e) => setText(e.target.value)} required />
        <button type="submit">Add item</button>
      </form>
    </section>
  );
}

export default function TripsPage() {
  const now = useNow();
  const [trips, setTrips] = useState<Trip[] | null>(null);
  const [detail, setDetail] = useState<TripDetail | null>(null);
  const [weather, setWeather] = useState<TripWeather | null>(null);
  const [error, setError] = useState(false);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);

  const load = useCallback(() => {
    fetchTrips()
      .then(async (list) => {
        setTrips(list);
        setError(false);
        setUpdatedAt(new Date().toISOString());
        const next = list.find((t) => t.status !== "done");
        if (!next) {
          setDetail(null);
          setWeather(null);
          return;
        }
        setDetail(await fetchTrip(next.id));
        fetchTripWeather(next.id).then(setWeather, () => setWeather(null));
      })
      .catch(() => setError(true));
  }, []);

  useEffect(load, [load]);

  const next = detail;
  const others = (trips ?? []).filter((t) => t.id !== next?.id);

  return (
    <SourcePage
      label="Trips"
      now={now}
      updatedAt={updatedAt}
      error={error}
      empty={false}
    >
      {trips === null ? null : (
        <>
          {next ? (
            <header className="trip-head">
              <h2>{next.name}</h2>
              <p>
                {next.destination}, {dates(next)}
              </p>
              <p className="trip-countdown">{countdown(next)}</p>
            </header>
          ) : (
            <p className="empty">No trips yet. Add your first trip.</p>
          )}
          {next && (
            <>
              <Bookings trip={next} reload={load} />
              <Weather weather={weather} />
              <Packing trip={next} reload={load} />
            </>
          )}
          {others.length > 0 && (
            <section aria-label="Other trips">
              <h2>Other trips</h2>
              <ul>
                {others.map((t) => (
                  <li key={t.id}>
                    <strong>{t.name}</strong> {t.destination}, {dates(t)}, {countdown(t)}
                  </li>
                ))}
              </ul>
            </section>
          )}
          <NewTripForm onAdded={load} />
        </>
      )}
    </SourcePage>
  );
}
