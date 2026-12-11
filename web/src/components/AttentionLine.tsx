import type { AttentionItem } from "../api/attention";
import { topicHref } from "../route";

/** One quiet line under the brief: the most urgent item as a link to its topic page. */
export function AttentionLine({ items }: { items: AttentionItem[] | null }) {
  const first = items?.[0];
  if (!items || !first) return null;
  const more = items.length - 1;
  return (
    <p className="attention-line">
      <a href={topicHref(first.topic)}>{first.text}</a>
      {more > 0 && <span className="attention-more"> +{more} more</span>}
    </p>
  );
}
