import { useState } from "react";

/** A small, quiet pill: "Guests" turns guest mode on, "Guests: off" turns it off again. */
export function GuestChip({
  active,
  toggle,
}: {
  active: boolean;
  toggle: (on: boolean) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const click = () => {
    setBusy(true);
    setFailed(false);
    toggle(!active).then(
      () => setBusy(false),
      () => {
        setBusy(false);
        setFailed(true);
      },
    );
  };
  return (
    <div className="guest-chip-row">
      {failed && (
        <span className="guest-chip-failed" role="alert">
          Could not change guest mode
        </span>
      )}
      <button
        type="button"
        className="guest-chip"
        data-active={active ? "true" : "false"}
        disabled={busy}
        onClick={click}
      >
        {active ? "Guests: off" : "Guests"}
      </button>
    </div>
  );
}
