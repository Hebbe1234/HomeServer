import { fetchShipClock, type ShipClock } from "../../api/shipClock";
import { Fold } from "../../components/Fold";
import { usePolled } from "../../hooks/usePolled";
import { defineSection, type ViewProps } from "../types";
import { cut } from "../text";
import { PANEL_POLL_MS } from "./panelViews";

const status = (clock: ShipClock) => (clock.amber ? "over a week out" : "on track");

function Mini({ data }: ViewProps<ShipClock>) {
  return (
    <section className="mini-section" aria-label="Ship clock">
      <h2 className="mini-title">Ship clock</h2>
      <p className="mini-line">{data.amber ? "Over a week out" : "On track"}</p>
      <p className="mini-line">{cut(data.message, 60)}</p>
    </section>
  );
}

function Medium({ data }: ViewProps<ShipClock>) {
  return (
    <section className="mini-section" aria-label="Ship clock">
      <h2 className="mini-title">Ship clock</h2>
      <p className="mini-line">
        {data.amber ? "Over a week out: " : ""}
        {data.message}
      </p>
      {data.hint && <p className="mini-line">{data.hint}</p>}
    </section>
  );
}

function Full({ data }: ViewProps<ShipClock>) {
  return (
    <Fold title={"Ship clock"} status={status(data)} attention={data.amber}>
      <section className="adm-dead ship-clock" aria-label="Ship clock" data-amber={data.amber}>
        <p style={data.amber ? { color: "#b45309", fontWeight: 600 } : undefined}>
          {data.amber ? "Over a week out: " : ""}
          {data.message}
        </p>
        {data.hint && <p className="adm-sub">{data.hint}</p>}
      </section>
    </Fold>
  );
}

export default defineSection<ShipClock>({
  use: () => {
    const clock = usePolled(fetchShipClock, PANEL_POLL_MS);
    return { data: clock, relevant: clock !== null && clock.status !== "not_enough_data" };
  },
  Mini,
  Medium,
  Full,
});
