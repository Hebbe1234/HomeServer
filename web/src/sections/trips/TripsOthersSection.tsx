import type { Trip } from "../../api/trips";
import { defineSection, type ViewProps } from "../types";
import { countdown, dates, useChosenTrip } from "./useTrips";

function Full({ data }: ViewProps<Trip[]>) {
  return (
    <section aria-label="Other trips">
      <h2>Other trips</h2>
      <ul>
        {data.map((t) => (
          <li key={t.id}>
            <strong>{t.name}</strong> {t.destination}, {dates(t)}, {countdown(t)}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Mini({ data }: ViewProps<Trip[]>) {
  return (
    <section className="mini-section" aria-label="Other trips">
      <h2 className="mini-title">Other trips</h2>
      {data.slice(0, 2).map((t) => (
        <p key={t.id} className="mini-line">
          {t.name}, {countdown(t)}
        </p>
      ))}
      {data.length > 2 && <p className="mini-line">+{data.length - 2} more</p>}
    </section>
  );
}

export default defineSection<Trip[]>({
  use: () => {
    const chosen = useChosenTrip();
    // The next trip has the sections above; these are all the others, as the page always listed them.
    const next = chosen?.all.find((t) => t.status !== "done");
    const others = chosen ? chosen.all.filter((t) => t.id !== next?.id) : null;
    return { data: others, relevant: others !== null && others.length > 0 };
  },
  Mini,
  Medium: Full,
  Full,
});
