import { GuestChip } from "../../components/GuestChip";
import { useSectionGuest } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  known: boolean;
  active: boolean;
  toggle: (on: boolean) => Promise<void>;
}

function Mini({ data }: ViewProps<Data>) {
  return (
    <section className="mini-section" aria-label="Guest mode">
      <h2 className="mini-title">Guests</h2>
      <p className="mini-line">{data.known ? `Guest mode is ${data.active ? "on" : "off"}` : "Guest mode unknown"}</p>
      <GuestChip active={data.active} toggle={data.toggle} />
    </section>
  );
}

function Card({ data }: ViewProps<Data>) {
  return <GuestChip active={data.active} toggle={data.toggle} />;
}

export default defineSection<Data>({
  use: () => {
    const { known, guestOn, toggle } = useSectionGuest();
    // While unknown the chip only offers to turn guest mode on: a tap on doubt must never reveal anything.
    return { data: { known, active: known && guestOn, toggle }, relevant: true };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
