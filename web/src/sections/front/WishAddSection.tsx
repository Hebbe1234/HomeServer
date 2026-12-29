import { addWish } from "../../api/coolingOff";
import { WishAdd } from "../../components/WishAdd";
import { defineSection } from "../types";
import { useWishCopies } from "../wishCopies";

function Mini() {
  const added = useWishCopies();
  return (
    <section className="mini-section" aria-label="Add a wish">
      <h2 className="mini-title">Add a wish</h2>
      <WishAdd add={addWish} onAdded={added} />
    </section>
  );
}

function Card() {
  const added = useWishCopies();
  return (
    <section className="wish" aria-label="Add a wish">
      <WishAdd add={addWish} onAdded={added} />
    </section>
  );
}

export default defineSection<true>({
  use: () => ({ data: true, relevant: true }),
  Mini,
  Medium: Card,
  Full: Card,
});
