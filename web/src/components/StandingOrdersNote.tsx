import type { StandingOrders } from "../api/standingOrders";

/**
 * One quiet line when some promise the hub made is not armed; nothing when all are, or without an answer.
 * `link`: false for whoever may not open the Standing orders page.
 */
export function StandingOrdersNote({ orders, link }: { orders: StandingOrders | null; link: boolean }) {
  if (orders === null || orders.not_armed <= 0) return null;
  const n = orders.not_armed;
  const text = n === 1 ? "1 promise is not armed" : `${n} promises are not armed`;
  return (
    <section className="standing-note" aria-label="Standing orders">
      <p className="standing-note-text">
        {link ? <a href="#/s/standing-orders">{text}</a> : text}
      </p>
    </section>
  );
}
