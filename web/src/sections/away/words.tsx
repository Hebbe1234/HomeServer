import type { NightShift } from "../../api/nightShift";
import { getSourcePage } from "../../pages/registry";
import { AWAY_DETAILS_HREF, sourceHref } from "../../route";

export const fmt = (n: number): string => n.toLocaleString("en-US");

export const pageName = (page: string): string => getSourcePage(page)?.label ?? page;

export function PageLink({ page }: { page: string }) {
  return getSourcePage(page) ? <a href={sourceHref(page)}>{pageName(page)}</a> : <>{pageName(page)}</>;
}

/** "+2 more", to the details page. */
export function More({ count }: { count: number }) {
  if (count <= 0) return null;
  return (
    <p>
      <a href={AWAY_DETAILS_HREF}>+{count} more</a>
    </p>
  );
}

export interface SourceRecords {
  page: string;
  kinds: [string, number][];
  total: number;
}

/** New records once per source, the busiest first. */
export function bySource(data: NightShift): SourceRecords[] {
  const pages = new Map<string, Map<string, number>>();
  for (const n of data.newRecords) {
    const kinds = pages.get(n.page) ?? new Map<string, number>();
    kinds.set(n.kind, (kinds.get(n.kind) ?? 0) + n.count);
    pages.set(n.page, kinds);
  }
  const sources = [...pages].map(([page, kinds]) => ({
    page,
    kinds: [...kinds].sort((a, b) => b[1] - a[1]),
    total: [...kinds.values()].reduce((a, b) => a + b, 0),
  }));
  return sources.sort((a, b) => b.total - a.total);
}
