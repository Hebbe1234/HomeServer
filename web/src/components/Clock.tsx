import { formatClock } from "../format";

/** The current time as HH:MM (24 hour). */
export function Clock({ now }: { now: Date }) {
  const text = formatClock(now);
  return (
    <time className="clock" dateTime={text}>
      {text}
    </time>
  );
}
