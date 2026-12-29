import { formatClock } from "../../format";

/** The verdict is told by symbol and word, never colour alone. */
export const VERDICT_INFO: Record<string, { symbol: string; label: string }> = {
  armed: { symbol: "✓", label: "armed" },
  waiting_on_stale_source: { symbol: "◐", label: "waiting on a stale source" },
  overdue: { symbol: "!", label: "overdue" },
  orphaned: { symbol: "✕", label: "orphaned" },
};

export function verdictInfo(verdict: string): { symbol: string; label: string } {
  return VERDICT_INFO[verdict] ?? { symbol: "?", label: verdict };
}

export function when(iso: string | null): string {
  if (iso === null) return "when its data says so";
  const d = new Date(iso);
  return `${d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })} ${formatClock(d)}`;
}

export function plural(n: number, one: string, many: string = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}
