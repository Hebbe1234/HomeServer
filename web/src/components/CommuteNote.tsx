import type { Commute, CommuteDirection } from "../api/commute";
import { formatAge } from "../age";

interface Props {
  commute: Commute | null;
  now: Date;
}

const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

/** Weekdays 06:00-09:00 and 14:30-18:00, local time: when the live drive time is the point. */
export function isRushHours(now: Date): boolean {
  const day = now.getDay();
  if (day === 0 || day === 6) return false;
  const minutes = now.getHours() * 60 + now.getMinutes();
  return (minutes >= 6 * 60 && minutes < 9 * 60) || (minutes >= 14 * 60 + 30 && minutes < 18 * 60);
}

const NO_CAUSE = "no known cause";

const minutesOf = (seconds: number) => Math.max(1, Math.round(seconds / 60));

function directionLabel(direction: string): string {
  return direction === "home_to_work" ? "To work" : "Home";
}

function deltaText(seconds: number | null): string {
  if (seconds === null) return "";
  const minutes = Math.round(seconds / 60);
  return minutes > 0 ? `+${minutes} min` : `${minutes} min`;
}

function verdictText(d: CommuteDirection): string {
  switch (d.verdict) {
    case "learning":
      return "learning typical times";
    case "normal":
      return "normal · leave now";
    case "lighter":
      return "light traffic · leave now";
    case "slower":
      return `${deltaText(d.delta_seconds)} · looks worse than usual`;
    case "much_slower":
      return `${deltaText(d.delta_seconds)} · leave a bit earlier`;
    default:
      return "";
  }
}

function dayWord(start: Date, now: Date): string {
  const startDay = new Date(start.getFullYear(), start.getMonth(), start.getDate()).getTime();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const diff = Math.round((startDay - today) / 86_400_000);
  if (diff <= 0) return "Today";
  if (diff === 1) return "Tomorrow";
  return WEEKDAYS[start.getDay()] ?? "";
}

function nextTypicalText(d: CommuteDirection, now: Date): string | null {
  const next = d.next_typical;
  if (!next) return null;
  const start = new Date(next.starts_at);
  const part = start.getHours() < 12 ? "morning" : "afternoon";
  return `${dayWord(start, now)} ${part} usually ${minutesOf(next.median_travel_seconds)} min, worst around ${next.worst_slot_start}`;
}

/** The direction that matters now: to work before noon, home after. */
export function commuteSummary(commute: Commute, now: Date) {
  const wanted = now.getHours() < 12 ? "home_to_work" : "work_to_home";
  const d = commute.directions.find((x) => x.direction === wanted) ?? commute.directions[0];
  if (d === undefined) return null;
  const rush = isRushHours(now);
  return {
    d,
    rush,
    label: directionLabel(d.direction),
    minutes: minutesOf(d.latest.travel_seconds),
    /** The verdict in the rush hours, otherwise how old the value is. */
    state:
      d.live && rush
        ? d.verdict
          ? verdictText(d)
          : null
        : d.live
          ? "just now"
          : `${formatAge(d.latest.observed_at, now)} ago`,
  };
}

/** The drive between home and work: live in the rush hours, otherwise the last value and the usual one. */
export function CommuteNote({ commute, now }: Props) {
  if (commute === null || commute.directions.length === 0) return null;
  const summary = commuteSummary(commute, now);
  if (summary === null) return null;
  const { d, rush, label, minutes, state } = summary;
  const next = !rush || !d.live ? nextTypicalText(d, now) : null;
  return (
    <section className={`commute${d.live ? "" : " commute-old"}`} aria-label="Commute">
      <div className="commute-now">
        <span className="commute-label">{label}</span>{" "}
        <span className="commute-value">{minutes}</span> <span className="commute-unit">min</span>
      </div>
      {d.live && rush ? (
        d.verdict && (
          <>
            <div className="commute-verdict">{state}</div>
            {d.cause && (
              <div className={`commute-cause${d.cause === NO_CAUSE ? " commute-cause-none" : ""}`}>
                {d.cause}
              </div>
            )}
          </>
        )
      ) : (
        <div className="commute-age">{state}</div>
      )}
      {next && <div className="commute-next">{next}</div>}
    </section>
  );
}
