import type { SourceBadge } from "../api/sourceBadges";
import { getSourcePage } from "../pages/registry";
import { EDITION_HREF, ENGINE_HREF, sourceHref } from "../route";

/** A quiet row of pills, one per enabled source page. Hidden when there is nothing to show. */
export function SourcesRow({
  badges,
  fresh,
  newsCount = null,
}: {
  badges: SourceBadge[] | null;
  /** Source ids with new records since the page was last opened. */
  fresh?: ReadonlySet<string>;
  /** Stories in today's Edition; null when there is none. */
  newsCount?: number | null;
}) {
  const shown = (badges ?? []).filter((b) => b.enabled && getSourcePage(b.id)?.entry !== "card");
  if (shown.length === 0 && newsCount === null) return null;
  return (
    <nav className="sources-row" aria-label="Sources">
      <h2 className="sources-heading">Sources</h2>
      <ul className="sources-pills">
        {newsCount !== null && (
          <li>
            <a className="source-pill" href={EDITION_HREF}>
              News <span className="source-pill-count">{newsCount}</span>
            </a>
          </li>
        )}
        <li>
          <a className="source-pill" href={ENGINE_HREF}>
            Engine room
          </a>
        </li>
        {shown.map((b) => {
          const classes = ["source-pill"];
          if (b.stale) classes.push("source-pill-stale");
          if (b.error) classes.push("source-pill-error");
          return (
            <li key={b.id}>
              <a className={classes.join(" ")} href={sourceHref(b.id)}>
                {b.label}
                {b.count !== null && " "}
                {b.count !== null && <span className="source-pill-count">{b.count}</span>}
                {b.stale && <span className="source-pill-age">old</span>}
                {b.error && <span className="source-pill-dot" role="img" aria-label="error" />}
                {b.attention && !b.error && <span className="source-pill-dot" role="img" aria-label="needs attention" />}
                {!b.error && !b.attention && fresh?.has(b.id) && getSourcePage(b.id) && (
                  <span className="source-pill-dot" role="img" aria-label="new" />
                )}
              </a>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
