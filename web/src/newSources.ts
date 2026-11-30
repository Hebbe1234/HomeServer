import { fetchNightShift, type NightShift } from "./api/nightShift";
import { readSeenAt } from "./sourceSeen";

const DAY_MS = 24 * 3_600_000;

type Fetcher = (since: string | null, signal?: AbortSignal) => Promise<NightShift>;

function hasNew(data: NightShift, id: string): boolean {
  return data.newRecords.some((n) => n.page === id && n.count > 0);
}

/**
 * Which of the source pages `ids` have new records since this browser last opened them. A source
 * never opened counts the last 24 hours. One request covers the oldest window; a source opened
 * more recently than that is asked again with its own `seenAt`.
 */
export async function findNewSources(
  ids: readonly string[],
  now: Date,
  signal?: AbortSignal,
  fetcher: Fetcher = fetchNightShift,
  seenOf: (id: string) => string | null = readSeenAt,
): Promise<Set<string>> {
  if (ids.length === 0) return new Set();
  const seen = new Map(ids.map((id) => [id, seenOf(id)] as const));
  const dayAgo = new Date(now.getTime() - DAY_MS).toISOString();
  const starts = [...seen.values()].map((s) => s ?? dayAgo);
  const baseline = starts.reduce((a, b) => (Date.parse(a) <= Date.parse(b) ? a : b));
  const base = await fetcher(baseline, signal);
  const result = new Set<string>();
  const refined = new Map<string, Promise<NightShift>>();
  await Promise.all(
    ids.map(async (id) => {
      if (!hasNew(base, id)) return;
      const start = seen.get(id) ?? dayAgo;
      if (Date.parse(start) <= Date.parse(baseline)) {
        result.add(id);
        return;
      }
      let own = refined.get(start);
      if (!own) {
        own = fetcher(start, signal);
        refined.set(start, own);
      }
      if (hasNew(await own, id)) result.add(id);
    }),
  );
  return result;
}
