import type { Garmin, GarminActivity } from "../../api/garmin";
import { GarminNote } from "../../components/GarminNote";
import { addDays, isoDate } from "../../format";
import { useGarmin } from "../../hooks/useGarmin";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  garmin: Garmin;
  now: Date;
}

/** "Running 5.0 km · 0:30, today", in the card's wording. */
function summary(a: GarminActivity, day: "today" | "yesterday"): string {
  const type = a.type.replace(/_/g, " ").trim() || "activity";
  const minutes = Math.round(a.duration_s / 60);
  const time = `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;
  const distance = a.distance_m > 0 ? `${(a.distance_m / 1000).toFixed(1)} km · ` : "";
  return `${type.charAt(0).toUpperCase()}${type.slice(1)} ${distance}${time}, ${day}`;
}

function lastActivity(garmin: Garmin, now: Date): string {
  const today = isoDate(now);
  const yesterday = addDays(today, -1);
  const newestFirst = [...garmin.activities].sort((x, y) => y.started_at.localeCompare(x.started_at));
  for (const a of newestFirst) {
    const day = isoDate(new Date(a.started_at));
    if (day === today) return summary(a, "today");
    if (day === yesterday) return summary(a, "yesterday");
  }
  return "No activities";
}

function Mini({ data: { garmin, now } }: ViewProps<Data>) {
  const slept = garmin.sleep[garmin.sleep.length - 1]?.sleep_hours;
  return (
    <section className="mini-section" aria-label="Garmin">
      <h2 className="mini-title">Garmin</h2>
      <p className="mini-line">{lastActivity(garmin, now)}</p>
      <p className="mini-line">Sleep {slept === null || slept === undefined ? "–" : `${slept.toFixed(1)} h`}</p>
      {garmin.stale && <p className="mini-line">No fresh data</p>}
    </section>
  );
}

function Card({ data }: ViewProps<Data>) {
  return <GarminNote garmin={data.garmin} now={data.now} />;
}

export default defineSection<Data>({
  use: () => {
    const garmin = useGarmin();
    const now = useSectionNow();
    // The card's own rule: nothing at all when Garmin has never delivered.
    const empty = garmin?.as_of === null && garmin.activities.length === 0 && garmin.sleep.length === 0;
    return { data: garmin ? { garmin, now } : null, relevant: garmin !== null && !empty };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
