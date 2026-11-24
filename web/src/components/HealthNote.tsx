import type { ServerHealth } from "../api/serverHealth";

/** Problems with the home server, shown only when something is wrong. */
export function HealthNote({ health }: { health: ServerHealth | null }) {
  if (!health || health.status === "ok" || health.problems.length === 0) return null;
  const critical = health.status === "critical";
  return (
    <div
      className={critical ? "health health-critical" : "health health-warn"}
      role={critical ? "alert" : "status"}
    >
      <strong>{critical ? "⚠ Critical" : "Warning"}</strong>
      <ul>
        {health.problems.map((p) => (
          <li key={p.check} className={p.level === "critical" ? "health-item-critical" : undefined}>
            Server: {p.message}
          </li>
        ))}
      </ul>
    </div>
  );
}
