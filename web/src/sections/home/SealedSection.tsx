import type { Sealed } from "../../api/sealed";
import { SealedCard, countdownText } from "../../components/SealedCard";
import { clockTime, formatDayMonth } from "../../format";
import { useSealed } from "../../hooks/useSealed";
import { useSectionGuest, useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  sealed: Sealed;
  now: Date;
  guest: boolean;
  act: ReturnType<typeof useSealed>["act"];
  rate: ReturnType<typeof useSealed>["rate"];
}

function Card({ data }: ViewProps<Data>) {
  return <SealedCard sealed={data.sealed} now={data.now} guest={data.guest} onAct={data.act} onRate={data.rate} />;
}

function Mini({ data: { sealed, now, guest } }: ViewProps<Data>) {
  const event = guest ? undefined : sealed.event;
  const countdown = guest || event ? null : countdownText(sealed.reveal_at, now);
  const title = event ? event.title : sealed.label;
  const line = [
    formatDayMonth(sealed.date),
    event && clockTime(event.starts_at),
    event?.venue,
    countdown !== null && `åbnes om ${countdown}`,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <section className="mini-section" aria-label={title}>
      <h2 className="mini-title">{title}</h2>
      <p className="mini-line">{line}</p>
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const { sealed, act, rate } = useSealed();
    const now = useSectionNow();
    const { guestOn } = useSectionGuest();
    return { data: sealed && { sealed, now, guest: guestOn, act, rate }, relevant: sealed !== null };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
