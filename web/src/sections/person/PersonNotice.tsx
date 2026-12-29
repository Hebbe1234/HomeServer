import { useSectionGuest } from "../PageData";
import { usePersonCard, usePersonName } from "./subject";

/** The Person page's word when the hub cannot be reached or does not know the person, and the aliases. */
export function PersonNotice() {
  const name = usePersonName();
  const { failed, loading, card } = usePersonCard(name);
  const { known, guestOn } = useSectionGuest();
  // A card fetched before the guests arrived must not stay up.
  if (known && guestOn) return null;
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach {name}
      </p>
    );
  }
  if (!loading && card === null) return <p className="empty">The hub does not know this person.</p>;
  if (!guestOn && card && card.aliases.length > 0) return <p className="person-aliases">Also: {card.aliases.join(", ")}</p>;
  return null;
}
