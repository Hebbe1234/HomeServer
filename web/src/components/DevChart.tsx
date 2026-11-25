import type { DevActivityDay } from "../api/devActivity";

const W = 300;
const H = 100;
const PAD = 4;

const SERIES = [
  { key: "backlog", label: "Backlog", cls: "dc-backlog" },
  { key: "ideas", label: "Ideas", cls: "dc-ideas" },
  { key: "merged_24h", label: "Merged", cls: "dc-merged" },
] as const;

/** Backlog, ideas and merged PRs per day as three quiet lines on one scale. Needs two days or more. */
export function DevChart({ history }: { history: DevActivityDay[] }) {
  if (history.length < 2) return <p className="empty">Collecting data</p>;
  const max = Math.max(1, ...history.flatMap((d) => SERIES.map((s) => d[s.key])));
  const x = (i: number) => PAD + (i / (history.length - 1)) * (W - 2 * PAD);
  const y = (v: number) => H - PAD - (v / max) * (H - 2 * PAD);
  const first = history[0] as DevActivityDay;
  const last = history[history.length - 1] as DevActivityDay;
  return (
    <figure className="dc">
      <svg
        className="dc-svg"
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`Backlog, ideas and merged pull requests per day, ${first.day} to ${last.day}`}
      >
        {SERIES.map((s) => (
          <polyline
            key={s.key}
            className={`dc-line ${s.cls}`}
            vectorEffect="non-scaling-stroke"
            fill="none"
            points={history.map((d, i) => `${x(i).toFixed(1)},${y(d[s.key]).toFixed(1)}`).join(" ")}
          />
        ))}
      </svg>
      <div className="dc-axis">
        <span>{first.day}</span>
        <span>{last.day}</span>
      </div>
      <ul className="dc-legend">
        {SERIES.map((s) => (
          <li key={s.key} className={s.cls}>
            {s.label}
          </li>
        ))}
      </ul>
    </figure>
  );
}
