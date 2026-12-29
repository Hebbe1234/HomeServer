import { fetchFreshStart, postFreshStart, type FreshStartAction, type FreshStartOffer } from "../../api/freshStart";
import { FreshStartCard } from "../../components/FreshStartCard";
import { FRESH_START_POLL_MS } from "../../hooks/useFreshStart";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useAnswered } from "../answered";
import { useDay, useInPreview } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { cut } from "../text";

const MINI_MAX = 60;

interface Data {
  offer: FreshStartOffer | null;
  act: (id: number, action: FreshStartAction) => Promise<void>;
}

/** Wrapped, so that "no offer" differs from "no answer yet". */
const load = (signal: AbortSignal) => fetchFreshStart(signal).then((offer) => ({ offer }));
const loadPreview = (signal: AbortSignal) => fetchFreshStart(signal, true).then((offer) => ({ offer }));

function Mini({ data }: ViewProps<Data>) {
  if (!data.offer) return null;
  const { name, message, kind } = data.offer;
  return (
    <section className="mini-section" aria-label="Fresh start">
      <h2 className="mini-title">Fresh start</h2>
      <p className="mini-line">{cut(name || message, MINI_MAX)}</p>
      <p className="mini-line">Lapsed {kind}: restart smaller or drop it</p>
    </section>
  );
}

function Card({ data }: ViewProps<Data>) {
  return <FreshStartCard offer={data.offer} onAct={data.act} />;
}

export default defineSection<Data>({
  use: () => {
    const { offset } = useDay();
    const preview = useInPreview(); // looking at a preview must not record the offer
    const { value, refetch } = usePolledWithRefetch(preview ? loadPreview : load, FRESH_START_POLL_MS);
    const [answered, answer] = useAnswered("fresh-start"); // every copy goes at once
    const act = async (id: number, action: FreshStartAction) => {
      await postFreshStart(id, action);
      answer(String(id));
      refetch();
    };
    return {
      data: value ? { offer: value.offer, act } : null,
      relevant: offset === 0 && !!value?.offer && !answered.has(String(value.offer.id)),
    };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
