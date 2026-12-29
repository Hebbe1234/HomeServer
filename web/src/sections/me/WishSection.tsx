import { formatMoney } from "../../api/budget";
import { answerWish, type Wish, type WishAnswer, type Wishes } from "../../api/coolingOff";
import { WishNote } from "../../components/WishNote";
import { useWishes } from "../../hooks/useWishes";
import { sectionHref } from "../../route";
import { defineSection, type ViewProps } from "../types";
import { useAnswered } from "../answered";
import { useWishCopies } from "../wishCopies";

interface Data {
  /** The drawer with only the due, unanswered items open. */
  wishes: Wishes;
  answer: (id: number, answer: WishAnswer) => Promise<Wish>;
  refresh: () => void;
}

/** One asking: a "wait" answer gives the item a new date, and then it is asked again. */
const askingOf = (w: Wish) => `${w.id}@${w.decide_on}`;

/** The card remembers what it has answered, so it starts afresh when the askings change. */
function Card({ wishes, answer, refresh }: Data) {
  return <WishNote key={wishes.open.map(askingOf).join()} wishes={wishes} answer={answer} refresh={refresh} />;
}

function Mini({ data: { wishes } }: ViewProps<Data>) {
  const shown = wishes.open.length > 3 ? 2 : 3;
  return (
    <section className="mini-section" aria-label="Cooling-off drawer">
      <h2 className="mini-title">Still want it?</h2>
      {wishes.open.slice(0, shown).map((w) => (
        <p key={w.id} className="mini-line">
          {w.name}, {formatMoney(w.price, "DKK")}
        </p>
      ))}
      {wishes.open.length > shown && <p className="mini-line">+{wishes.open.length - shown} more</p>}
    </section>
  );
}

function Medium({ data: { wishes, answer, refresh } }: ViewProps<Data>) {
  const more = wishes.open.length - 1;
  return (
    <>
      <Card wishes={{ ...wishes, open: wishes.open.slice(0, 1) }} answer={answer} refresh={refresh} />
      {more > 0 && <a href={sectionHref("wish")}>+{more} more to decide</a>}
    </>
  );
}

function Full({ data: { wishes, answer, refresh } }: ViewProps<Data>) {
  return <Card wishes={wishes} answer={answer} refresh={refresh} />;
}

export default defineSection<Data>({
  use: () => {
    const { wishes, refresh } = useWishes();
    const [answered, addAnswer] = useAnswered("wish");
    const changed = useWishCopies(refresh);
    if (!wishes) return { data: null, relevant: false };
    const open = wishes.open.filter((w) => w.due && !answered.has(askingOf(w)));
    const answer = (id: number, choice: WishAnswer) => {
      const asked = open.find((w) => w.id === id);
      return answerWish(id, choice).then((wish) => {
        if (asked) addAnswer(askingOf(asked));
        return wish;
      });
    };
    return { data: { wishes: { ...wishes, open }, answer, refresh: changed }, relevant: open.length > 0 };
  },
  Mini,
  Medium,
  Full,
});
