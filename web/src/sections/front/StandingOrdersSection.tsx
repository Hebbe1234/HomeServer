import type { StandingOrders } from "../../api/standingOrders";
import { StandingOrdersNote } from "../../components/StandingOrdersNote";
import { useStandingOrders } from "../../hooks/useStandingOrders";
import { sourceHref } from "../../route";
import { defineSection, type ViewProps } from "../types";

function Mini({ data }: ViewProps<StandingOrders>) {
  const n = data.not_armed;
  return (
    <section className="mini-section" aria-label="Standing orders">
      <h2 className="mini-title">Standing orders</h2>
      <p className="mini-line">
        <a href={sourceHref("standing-orders")}>{n === 1 ? "1 promise is not armed" : `${n} promises are not armed`}</a>
      </p>
    </section>
  );
}

function Card({ data }: ViewProps<StandingOrders>) {
  return <StandingOrdersNote orders={data} />;
}

export default defineSection<StandingOrders>({
  use: () => {
    const orders = useStandingOrders();
    return { data: orders, relevant: (orders?.not_armed ?? 0) > 0 };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
