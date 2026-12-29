import { addWish } from "../../api/coolingOff";
import { WishAdd } from "../../components/WishAdd";
import { defineSection } from "../types";

/** Only adds wishes; the lists that show them load on their own pages. */
const nothingToReload = () => {};

function Mini() {
  return (
    <section className="mini-section" aria-label="Add a wish">
      <h2 className="mini-title">Add a wish</h2>
      <WishAdd add={addWish} onAdded={nothingToReload} />
    </section>
  );
}

function Card() {
  return (
    <section className="wish" aria-label="Add a wish">
      <WishAdd add={addWish} onAdded={nothingToReload} />
    </section>
  );
}

export default defineSection<true>({
  use: () => ({ data: true, relevant: true }),
  Mini,
  Medium: Card,
  Full: Card,
});
