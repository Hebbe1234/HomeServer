import { useState } from "react";

import { dismiss, isDismissed } from "../healthDismissed";
import type { RunwayItem, ServerHealth } from "../api/serverHealth";

const RUNWAY_ITEMS = 3;

function daysLeft(days: number): string {
  if (days <= 0) return "expires today";
  return `${days} ${days === 1 ? "day" : "days"} left`;
}

/** The most urgent expirables (already sorted by the hub), at most three. */
function urgentRunway(
  health: ServerHealth,
): (RunwayItem & { days_left: number })[] {
  const urgent: (RunwayItem & { days_left: number })[] = [];
  for (const item of health.runway ?? []) {
    if (item.urgent && item.days_left !== null)
      urgent.push({ ...item, days_left: item.days_left });
  }
  return urgent.slice(0, RUNWAY_ITEMS);
}

function DismissButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button
      type="button"
      className="health-dismiss"
      aria-label={`Dismiss ${label}`}
      title="Hide until tomorrow"
      onClick={onClick}
    >
      ×
    </button>
  );
}

/** Problems with the home server and things about to run out, shown only when there are any. */
export function HealthNote({ health }: { health: ServerHealth | null }) {
  // Bumped on dismiss so the note re-reads which warnings are still hidden.
  const [, setDismissals] = useState(0);
  if (!health) return null;
  const problemKey = (check: string) => `problem:${check}`;
  const runwayKey = (name: string) => `runway:${name}`;
  const problems = (health.status === "ok" ? [] : health.problems).filter(
    (p) => p.level === "critical" || !isDismissed(problemKey(p.check)),
  );
  const runway = urgentRunway(health).filter(
    (r) => !isDismissed(runwayKey(r.name)),
  );
  const hide = (key: string) => {
    dismiss(key);
    setDismissals((n) => n + 1);
  };
  if (problems.length === 0 && runway.length === 0) return null;
  const critical = health.status === "critical" && problems.length > 0;
  const label = critical
    ? "⚠ Critical"
    : problems.length > 0
      ? "Warning"
      : "Runway";
  return (
    <div
      className={critical ? "health health-critical" : "health health-warn"}
      role={critical ? "alert" : "status"}
    >
      <strong>{label}</strong>
      <ul>
        {problems.map((p) => (
          <li
            key={p.check}
            className={
              p.level === "critical" ? "health-item-critical" : undefined
            }
          >
            Server: {p.message}
            {p.level !== "critical" && (
              <DismissButton
                label={p.message}
                onClick={() => hide(problemKey(p.check))}
              />
            )}
          </li>
        ))}
        {runway.map((r) => (
          <li key={runwayKey(r.name)} title={r.renew_hint}>
            {r.name}: {daysLeft(r.days_left)} ({r.renew_hint})
            <DismissButton
              label={r.name}
              onClick={() => hide(runwayKey(r.name))}
            />
          </li>
        ))}
      </ul>
    </div>
  );
}
