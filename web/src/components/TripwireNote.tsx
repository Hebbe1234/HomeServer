import type { FiredTripwire } from "../api/tripwires";
import { useLatchedTripwires } from "../hooks/useLatchedTripwires";

interface Props {
  tripwires: FiredTripwire[] | undefined;
  /** Called once per firing, when it first appears; defaults to telling the hub. */
  onShown?: (id: number) => void;
}

/**
 * "You asked me to watch": tripwires that fired since the screen last showed them. Each firing is
 * reported as shown once, and stays on screen until the page is reloaded.
 */
export function TripwireNote({ tripwires, onShown }: Props) {
  const latched = useLatchedTripwires(tripwires, onShown);

  if (latched.length === 0) return null;
  return (
    <section className="tripwires" aria-label="You asked me to watch">
      <h2 className="tripwires-heading">You asked me to watch</h2>
      <ul className="tripwires-list">
        {latched.map((t) => (
          <li key={`${t.id}@${t.fired_at}`} className="tripwire">
            {t.text}
            {t.fired_value !== null && (
              <span className="tripwire-value"> ({t.fired_value})</span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
