import type { DevActivityDay } from "../api/devActivity";

const W = 300;
const H = 60;
const PAD = 4;

/** Running total of merged PRs: one line that only goes up. Needs two days that carry a total. */
export function MergedTotalChart({ history }: { history: DevActivityDay[] }) {
  const points = history.flatMap((d) =>
    d.merged_total === null ? [] : [{ day: d.day, v: d.merged_total }],
  );
  const first = points[0];
  const last = points[points.length - 1];
  if (first === undefined || last === undefined || points.length < 2)
    return null;
  const span = Math.max(1, last.v - first.v);
  const x = (i: number) => PAD + (i / (points.length - 1)) * (W - 2 * PAD);
  const y = (v: number) => H - PAD - ((v - first.v) / span) * (H - 2 * PAD);
  return (
    <figure className="dc dc-total">
      <svg
        className="dc-svg"
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`Merged pull requests, running total, ${first.day} to ${last.day}: ${first.v} to ${last.v}`}
      >
        <polyline
          className="dc-line dc-merged"
          vectorEffect="non-scaling-stroke"
          fill="none"
          points={points
            .map((p, i) => `${x(i).toFixed(1)},${y(p.v).toFixed(1)}`)
            .join(" ")}
        />
      </svg>
      <div className="dc-axis">
        <span>{first.day}</span>
        <span>Running total</span>
      </div>
    </figure>
  );
}
