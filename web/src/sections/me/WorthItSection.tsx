import { fetchWorthIt, formatKr, formatPurchaseDay, type WorthItCardData } from "../../api/worthIt";
import { WorthItCard } from "../../components/WorthItCard";
import { usePolled } from "../../hooks/usePolled";
import { WORTH_IT_POLL_MS } from "../../hooks/useWorthIt";
import { sectionHref } from "../../route";
import { defineSection, type ViewProps } from "../types";
import { useAnswered } from "../answered";

interface Answer {
  card: WorthItCardData | null;
}

interface Data extends Answer {
  onAnswered: (transactionId: string) => void;
}

// Wrapped, so that "nothing to ask about" differs from "no answer yet".
const load = (signal: AbortSignal): Promise<Answer> => fetchWorthIt(signal).then((card) => ({ card }));

function Mini({ data: { card } }: ViewProps<Data>) {
  if (!card) return null;
  return (
    <section className="mini-section" aria-label="Worth it?">
      <h2 className="mini-title">Worth it?</h2>
      <p className="mini-line">
        {formatKr(card.amount)}, {card.category}
      </p>
      <p className="mini-line">{formatPurchaseDay(card.date)}</p>
      <a className="mini-open" href={sectionHref("worth-it")} aria-label="Worth it? Answer">
        Answer
      </a>
    </section>
  );
}

function Card({ data }: ViewProps<Data>) {
  return <WorthItCard card={data.card} onAnswered={data.onAnswered} />;
}

export default defineSection<Data>({
  use: () => {
    const answer = usePolled(load, WORTH_IT_POLL_MS);
    const [answered, onAnswered] = useAnswered("worth-it");
    const card = answer?.card ?? null;
    return {
      data: answer ? { card, onAnswered } : null,
      relevant: card !== null && !answered.has(card.transaction_id),
    };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
