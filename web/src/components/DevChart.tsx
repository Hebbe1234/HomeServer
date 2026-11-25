import { useState } from "react";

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
  const [hover, setHover] = useState<number | null>(null);
  const [pinned, setPinned] = useState<number | null>(null);
  if (history.length < 2) return <p className="empty">Collecting data</p>;
  const max = Math.max(
    1,
    ...history.flatMap((d) => SERIES.map((s) => d[s.key])),
  );
  const x = (i: number) => PAD + (i / (history.length - 1)) * (W - 2 * PAD);
  const y = (v: number) => H - PAD - (v / max) * (H - 2 * PAD);
  const first = history[0] as DevActivityDay;
  const last = history[history.length - 1] as DevActivityDay;
  const nearest = (event: { clientX: number }, el: Element) => {
    const rect = el.getBoundingClientRect();
    const frac = rect.width > 0 ? (event.clientX - rect.left) / rect.width : 0;
    const i = Math.round(
      ((frac * W - PAD) / (W - 2 * PAD)) * (history.length - 1),
    );
    return Math.min(history.length - 1, Math.max(0, i));
  };
  const step = (delta: number) => {
    const from = hover ?? pinned;
    setHover(
      from === null
        ? delta > 0
          ? 0
          : history.length - 1
        : Math.min(history.length - 1, Math.max(0, from + delta)),
    );
  };
  const active = hover ?? pinned;
  const shown = active === null ? null : (history[active] as DevActivityDay);
  return (
    <figure className="dc">
      <div className="dc-plot">
        <svg
          tabIndex={0}
          onPointerMove={(e) => setHover(nearest(e, e.currentTarget))}
          onPointerLeave={() => setHover(null)}
          onClick={(e) => {
            const i = nearest(e, e.currentTarget);
            setPinned(pinned === i ? null : i);
            setHover(null);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") step(1);
            else if (e.key === "ArrowLeft") step(-1);
            else if (e.key === "Escape") {
              setHover(null);
              setPinned(null);
            } else if (e.key === "Enter" || e.key === " ") {
              if (hover !== null) setPinned(pinned === hover ? null : hover);
            } else return;
            e.preventDefault();
          }}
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
              points={history
                .map((d, i) => `${x(i).toFixed(1)},${y(d[s.key]).toFixed(1)}`)
                .join(" ")}
            />
          ))}
        </svg>
        {active !== null && shown && (
          <>
            <span
              className="dc-guide"
              style={{ left: `${(x(active) / W) * 100}%` }}
            />
            {SERIES.map((s) => (
              <span
                key={s.key}
                className={`dc-dot ${s.cls}`}
                style={{
                  left: `${(x(active) / W) * 100}%`,
                  top: `${(y(shown[s.key]) / H) * 100}%`,
                }}
              />
            ))}
          </>
        )}
      </div>
      <p
        className="dc-readout"
        data-testid={shown ? "dc-readout" : undefined}
        aria-live="polite"
      >
        {shown
          ? `${shown.day} · ${SERIES.map((s) => `${s.label} ${shown[s.key]}`).join(" · ")}`
          : "Hover, tap or use the arrow keys to read a day"}
      </p>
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
