import { formatMoney } from "../../api/budget";
import { addWish, answerWish, type Wishes } from "../../api/coolingOff";
import { WishDrawer } from "../../components/WishDrawer";
import { isoDate } from "../../format";
import { useWishes } from "../../hooks/useWishes";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { useWishCopies } from "../wishCopies";

interface Data {
  wishes: Wishes;
  now: Date;
  refresh: () => void;
}

function Drawer({ data: { wishes, now, refresh } }: ViewProps<Data>) {
  return <WishDrawer wishes={wishes} today={isoDate(now)} add={addWish} answer={answerWish} refresh={refresh} />;
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const { wishes, refresh } = useWishes();
    const changed = useWishCopies(refresh);
    return { data: wishes ? { wishes, now, refresh: changed } : null, relevant: wishes !== null };
  },
  Mini: ({ data: { wishes } }) => (
    <section className="mini-section" aria-label="Cooling-off drawer">
      <h2 className="mini-title">Cooling-off drawer</h2>
      <p className="mini-line">{wishes.open.length === 0 ? "Nothing in the drawer" : `${wishes.open.length} waiting`}</p>
      {wishes.saved_total > 0 && <p className="mini-line">Saved {formatMoney(wishes.saved_total, "DKK")}</p>}
    </section>
  ),
  Medium: Drawer,
  Full: Drawer,
});
