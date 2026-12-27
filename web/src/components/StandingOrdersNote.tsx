import type { StandingOrders } from "../api/standingOrders";

/** One quiet line when some promise the hub made is not armed; nothing when all are, or without an answer. */
export function StandingOrdersNote({ orders }: { orders: StandingOrders | null }) {
  if (orders === null || orders.not_armed <= 0) return null;
  const n = orders.not_armed;
  return (
    <section className="standing-note" aria-label="Standing orders">
      <p className="standing-note-text">
        <a href="#/s/standing-orders">
          {n === 1 ? "1 promise is not armed" : `${n} promises are not armed`}
        </a>
      </p>
    </section>
  );
}
