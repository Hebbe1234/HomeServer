import type { DevActivity, DevActivityDay } from "../../api/devActivity";
import { DevChart } from "../../components/DevChart";
import { Fold } from "../../components/Fold";
import { MergedTotalChart } from "../../components/MergedTotalChart";
import { sectionHref } from "../../route";
import { defineSection, type ViewProps } from "../types";
import { useDevActivity } from "./useDevActivity";

const DAY_MS = 86_400_000;
const WEEK = 7;

const utc = (day: string) => Date.parse(`${day}T00:00:00Z`);
const shift = (day: string, days: number) => new Date(utc(day) + days * DAY_MS).toISOString().slice(0, 10);
const daysBetween = (from: string, to: string) => Math.round((utc(to) - utc(from)) / DAY_MS);

export interface WeekChange {
  backlog: number;
  merged: number;
  /** The real number of days covered: fewer than seven when history has gaps or is short. */
  days: number;
}

/**
 * The change over the last week, matched by date. The earlier point is the latest entry on or before
 * a week before the last day (or the earliest one, when there is none that old). Merged is the difference
 * of the running totals, or, when one of them is null, the sum of the daily counts after the earlier point.
 */
export function weekChange(history: DevActivityDay[]): WeekChange | null {
  const sorted = [...history].sort((a, b) => (a.day < b.day ? -1 : a.day > b.day ? 1 : 0));
  const last = sorted[sorted.length - 1];
  const first = sorted[0];
  if (!last || !first || sorted.length < 2) return null;
  const cutoff = shift(last.day, -WEEK);
  let earlier = first;
  for (const d of sorted) if (d.day <= cutoff) earlier = d;
  const days = daysBetween(earlier.day, last.day);
  if (days <= 0) return null;
  const merged =
    last.merged_total !== null && earlier.merged_total !== null
      ? last.merged_total - earlier.merged_total
      : sorted.filter((d) => d.day > earlier.day).reduce((sum, d) => sum + d.merged_24h, 0);
  return { backlog: last.backlog - earlier.backlog, merged, days };
}

const span = (days: number) => `in ${days} ${days === 1 ? "day" : "days"}`;

function backlogWords({ backlog, days }: WeekChange): string {
  if (backlog === 0) return `Backlog unchanged ${span(days)}`;
  return `Backlog ${backlog < 0 ? "down" : "up"} ${Math.abs(backlog)} ${span(days)}`;
}

export default defineSection<DevActivity>({
  use: () => {
    const data = useDevActivity();
    return { data, relevant: data !== null };
  },
  Mini: ({ data }) => {
    const week = weekChange(data.history);
    const stale = data.stale && <p className="mini-line quiet-line">Out of date</p>;
    return (
      <section className="mini-section" aria-label="Dev history">
        <h2 className="mini-title">Dev history</h2>
        {week ? (
          <>
            <p className="mini-line">{backlogWords(week)}</p>
            <p className="mini-line">
              Merged {week.merged} {span(week.days)}
            </p>
          </>
        ) : (
          <p className="mini-line quiet-line">Collecting data</p>
        )}
        {stale}
      </section>
    );
  },
  Medium: ({ data }) => (
    <section aria-label="Dev history">
      <h2 className="cu-title">Dev history</h2>
      <DevChart history={data.history} />
      {data.stale && <p className="quiet-line">Out of date</p>}
      <p>
        <a href={sectionHref("dev-history")}>All details</a>
      </p>
    </section>
  ),
  Full: ({ data }: ViewProps<DevActivity>) => (
    <>
      {data.stale && <p className="quiet-line">Out of date</p>}
      <Fold title="Daily history" status={`${data.history.length} days`}>
        <DevChart history={data.history} />
        <MergedTotalChart history={data.history} />
      </Fold>
    </>
  ),
});
