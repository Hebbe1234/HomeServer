import { usePersonCard, usePersonName } from "./subject";

/** The Person page's word when the hub cannot be reached or does not know the person, and the aliases. */
export function PersonNotice() {
  const name = usePersonName();
  const { failed, loading, card } = usePersonCard(name);
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach {name}
      </p>
    );
  }
  if (!loading && card === null) return <p className="empty">The hub does not know this person.</p>;
  if (card && card.aliases.length > 0) return <p className="person-aliases">Also: {card.aliases.join(", ")}</p>;
  return null;
}
