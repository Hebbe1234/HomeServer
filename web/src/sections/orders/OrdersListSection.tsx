import type { StandingOrder, StandingOrders } from "../../api/standingOrders";
import { usePolled } from "../../hooks/usePolled";
import { defineSection, type ViewProps } from "../types";
import { ORDERS_POLL_MS, ordersRequest } from "./useOrdersPage";
import { plural, verdictInfo, when } from "./words";

function Row({ o }: { o: StandingOrder }) {
  const v = verdictInfo(o.verdict);
  const body = (
    <>
      <span className="so-text">{o.text}</span>
      <span className="so-when">Next: {when(o.next_fire_at)}</span>
      <span className={`so-badge so-${o.verdict}`}>
        <span aria-hidden="true">{v.symbol}</span> {v.label}
      </span>
    </>
  );
  return (
    <li className="so-row">
      {o.link ? (
        <a className="so-link" href={o.link}>
          {body}
        </a>
      ) : (
        <div className="so-link">{body}</div>
      )}
    </li>
  );
}

/** Everything the hub has promised: text, next time it can fire, and tonight's verdict. */
function Full({ data }: ViewProps<StandingOrders>) {
  return (
    <>
      {data.groups.map((g) => (
        <section key={g.kind} className="so-group" aria-label={g.kind}>
          <h2 className="so-kind">{g.kind.replace(/_/g, " ")}</h2>
          <ul className="so-list">
            {g.promises.map((o) => (
              <Row key={o.key} o={o} />
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}

function Mini({ data }: ViewProps<StandingOrders>) {
  const total = data.groups.reduce((n, g) => n + g.promises.length, 0);
  return (
    <section className="mini-section" aria-label="Promises">
      <h2 className="mini-title">Promises</h2>
      <p className="mini-line">{plural(total, "promise")}</p>
      <p className="mini-line">{data.not_armed > 0 ? `${data.not_armed} not armed` : "All armed"}</p>
    </section>
  );
}

export default defineSection<StandingOrders>({
  use: () => {
    const orders = usePolled(ordersRequest, ORDERS_POLL_MS);
    return { data: orders, relevant: orders !== null && orders.groups.length > 0, showWhenAlways: true };
  },
  Mini,
  Medium: Full,
  Full,
});
