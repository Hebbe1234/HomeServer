import type { Shipped } from "../api/shipped";

/** Sunday and Monday only (local day of the week). */
export function shippedDue(now: Date): boolean {
  return now.getDay() === 0 || now.getDay() === 1;
}

export function hasShipped(shipped: Shipped | null): boolean {
  return shipped !== null && !shipped.dismissed && shipped.items.length > 0;
}

/**
 * "New this week": what the builders shipped, one tap anywhere on the button hides it. With `force`
 * the latest week is shown when it is not due as well, then without the button.
 */
export function ShippedCard({
  shipped,
  now,
  onDismiss,
  force = false,
}: {
  shipped: Shipped | null;
  now: Date;
  onDismiss: () => void;
  force?: boolean;
}) {
  const due = shippedDue(now) && hasShipped(shipped);
  if (shipped === null || (!due && !(force && shipped.items.length > 0))) return null;
  return (
    <section className="shipped-card" aria-label="New this week">
      <h2 className="shipped-title">New this week</h2>
      <ul className="shipped-list">
        {shipped.items.map((item) => (
          <li key={`${item.area}:${item.sentence}`}>
            {item.link ? <a href={item.link}>{item.plain ?? item.sentence}</a> : (item.plain ?? item.sentence)}
          </li>
        ))}
      </ul>
      {due && (
        <button type="button" className="shipped-dismiss" onClick={onDismiss}>
          Got it
        </button>
      )}
    </section>
  );
}
