import type { StandingOrders } from "../../api/standingOrders";
import { StandingOrdersNote } from "../../components/StandingOrdersNote";
import { useStandingOrders } from "../../hooks/useStandingOrders";
import { sourceHref } from "../../route";
import { useSectionGuest } from "../PageData";
import { defineSection, type ViewProps } from "../types";

function Mini({ data }: ViewProps<StandingOrders>) {
  // The page it leads to is private; guestOn is also true while that is not known.
  const { guestOn } = useSectionGuest();
  const n = data.not_armed;
  const text = n === 1 ? "1 promise is not armed" : `${n} promises are not armed`;
  return (
    <section className="mini-section" aria-label="Standing orders">
      <h2 className="mini-title">Standing orders</h2>
      <p className="mini-line">
        {guestOn ? text : <a href={sourceHref("standing-orders")}>{text}</a>}
      </p>
    </section>
  );
}

function Card({ data }: ViewProps<StandingOrders>) {
  return <StandingOrdersNote orders={data} link={!useSectionGuest().guestOn} />;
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
