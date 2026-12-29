import { useId } from "react";

import type { LineQuality, LineSeriesPoint } from "../api/line";

const TARGET = "https";
const W = 240;
const H = 48;

/** Latency of the HTTPS probe as a polyline; failed buckets drop to the baseline in accent. */
function Chart({ points }: { points: LineSeriesPoint[] }) {
  if (points.length < 2) return null;
  const max = Math.max(1, ...points.map((p) => p.median_ms ?? 0));
  const step = W / (points.length - 1);
  const y = (p: LineSeriesPoint) => (p.median_ms === null ? H : H - (p.median_ms / max) * (H - 4) - 2);
  const path = points.map((p, i) => `${i === 0 ? "M" : "L"}${(i * step).toFixed(1)} ${y(p).toFixed(1)}`).join(" ");
  return (
    <svg
      className="line-chart"
      viewBox={`0 0 ${W} ${H}`}
      preserveAspectRatio="none"
      role="img"
      aria-label={`Latency over the last 24 hours, peak ${Math.round(max)} ms`}
    >
      <path d={path} fill="none" stroke="currentColor" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
      {points.map((p, i) =>
        p.failures > 0 ? <circle key={p.at} className="line-fail" cx={i * step} cy={H - 2} r="2" /> : null,
      )}
    </svg>
  );
}

/** Network page card: the week's verdict and a 24 h latency chart. Hidden without data. */
export function LineCard({ line }: { line: LineQuality | null }) {
  const id = useId();
  if (!line || line.status !== "ok") return null;
  const points = line.series.filter((p) => p.target === TARGET);
  return (
    <section className="net-section line-card" aria-labelledby={id}>
      <h2 id={id}>Internet line</h2>
      <p className="line-verdict">{line.verdict ?? "The line looks fine this week."}</p>
      <Chart points={points} />
    </section>
  );
}
