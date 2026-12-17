import { useState } from "react";

import type { BreakingItem } from "../api/news";

function ago(minutes: number): string {
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  return `${Math.floor(minutes / 60)} h ago`;
}

/** Breaking-news banner at the top of the Day screen: the newest item, "+N more" for the rest. */
export function BreakingBanner({
  items,
  onDismiss,
}: {
  items: BreakingItem[] | null;
  onDismiss: (id: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  if (!items || items.length === 0) return null;
  const shown = expanded ? items : items.slice(0, 1);
  const more = items.length - shown.length;
  return (
    <section className="breaking" aria-label="Breaking news">
      <ul className="breaking-list">
        {shown.map((item) => (
          <li key={item.id} className="breaking-item">
            <div className="breaking-main">
              <span className="breaking-meta">
                <span className="breaking-source">{item.source}</span>
                <span className="breaking-age">{ago(item.minutes_ago)}</span>
              </span>
              <a className="breaking-link" href={item.link} target="_blank" rel="noopener noreferrer">
                {item.title}
              </a>
            </div>
            <button
              type="button"
              className="breaking-close"
              aria-label={`Dismiss: ${item.title}`}
              onClick={() => onDismiss(item.id)}
            >
              ×
            </button>
          </li>
        ))}
      </ul>
      {more > 0 && (
        <button type="button" className="breaking-more" onClick={() => setExpanded(true)}>
          {`+${more} more`}
        </button>
      )}
    </section>
  );
}
