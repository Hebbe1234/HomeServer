import { useState } from "react";

import type { GapDay, Gaps, GapState } from "../../api/gaps";
import { some } from "../home/text";
import { defineSection, type ViewProps } from "../types";
import { useGaps } from "./useGaps";

/** State is told by colour, symbol and word, so it never relies on colour alone. */
export const STATE_INFO: Record<GapState, { symbol: string; label: string }> = {
  complete: { symbol: "✓", label: "complete" },
  partial: { symbol: "◐", label: "partial" },
  missing: { symbol: "✕", label: "missing" },
  unknown: { symbol: "?", label: "unknown (before the first logged run)" },
  permanent: { symbol: "■", label: "permanent gap (cannot be backfilled)" },
};

const LEGEND_ORDER: GapState[] = ["complete", "partial", "missing", "permanent", "unknown"];

/** The tooltip text of a day cell. */
export function dayTitle(source: string, d: GapDay): string {
  return `${source}, ${d.day}: ${STATE_INFO[d.state].label}, ${d.ok_runs} of ${d.expected_runs} runs`;
}

function Cell({ source, d, selected, onPick }: { source: string; d: GapDay; selected: boolean; onPick: () => void }) {
  const text = dayTitle(source, d);
  return (
    <button
      type="button"
      className={`gap-cell gap-${d.state}${selected ? " gap-selected" : ""}`}
      title={text}
      aria-label={text}
      aria-pressed={selected}
      onClick={onPick}
    >
      <span aria-hidden="true">{STATE_INFO[d.state].symbol}</span>
    </button>
  );
}

/** The completeness grid: one row per source, one cell per day, hourly detail on tap for dense sources. */
function Grid({ data }: ViewProps<Gaps>) {
  const [picked, setPicked] = useState<{ source: string; day: string } | null>(null);
  const pickedSource = data.sources.find((s) => s.source === picked?.source);
  const pickedDay = pickedSource?.days.find((d) => d.day === picked?.day);
  return (
    <>
      <p className="forecast-intro">
        Was the data collected? One row per source, one cell per day for the last {data.days} days, oldest on the left.
        Tap a day for details; for sources polled often it also shows the hours.
      </p>
      <ul className="gap-legend" aria-label="Legend">
        {LEGEND_ORDER.map((s) => (
          <li key={s}>
            <span className={`gap-cell gap-${s}`} aria-hidden="true">
              {STATE_INFO[s].symbol}
            </span>{" "}
            {STATE_INFO[s].label}
          </li>
        ))}
      </ul>
      <div className="gap-grid">
        {data.sources.map((s) => (
          <div key={s.source} className="gap-row" role="group" aria-label={s.source}>
            <span className="gap-name">{s.source}</span>
            <span className="gap-cells">
              {s.days.map((d) => (
                <Cell
                  key={d.day}
                  source={s.source}
                  d={d}
                  selected={picked?.source === s.source && picked.day === d.day}
                  onPick={() => setPicked({ source: s.source, day: d.day })}
                />
              ))}
            </span>
          </div>
        ))}
      </div>
      {pickedSource && pickedDay && (
        <section className="gap-detail" aria-label="Day details" role="status">
          <p>{dayTitle(pickedSource.source, pickedDay)}</p>
          {pickedDay.hours && (
            <div className="gap-hours" aria-label="Hours">
              {pickedDay.hours.map((h, i) => {
                const text = `${String(i).padStart(2, "0")}:00 ${STATE_INFO[h].label}`;
                return (
                  <span key={i} className={`gap-cell gap-${h}`} title={text} aria-label={text}>
                    <span aria-hidden="true">{STATE_INFO[h].symbol}</span>
                  </span>
                );
              })}
            </div>
          )}
        </section>
      )}
    </>
  );
}

function Mini({ data }: ViewProps<Gaps>) {
  const missing = data.sources.filter((s) => (s.counts.missing ?? 0) > 0);
  return (
    <section className="mini-section" aria-label="Data completeness">
      <h2 className="mini-title">Data completeness</h2>
      <p className="mini-line">
        {data.sources.length} {data.sources.length === 1 ? "source" : "sources"} over {data.days}{" "}
        {data.days === 1 ? "day" : "days"}
      </p>
      <p className="mini-line">
        {missing.length === 0 ? "No missing days" :  `Missing days in ${missing.length}: ${some(
              missing.map((s) => s.source),
              2,
            )}`}
      </p>
    </section>
  );
}

export default defineSection<Gaps>({
  use: () => {
    const data = useGaps();
    return { data, relevant: data !== null && data.sources.length > 0 };
  },
  Mini,
  Medium: Grid,
  Full: Grid,
});
