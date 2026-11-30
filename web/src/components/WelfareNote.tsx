import { useState } from "react";

import type { WelfareStatus } from "../api/welfare";

interface Props {
  welfare: WelfareStatus;
  confirm: () => Promise<WelfareStatus>;
}

/** A calm one-tap card, shown only while the hub is nudging. Nothing at all otherwise. */
export function WelfareNote({ welfare, confirm }: Props) {
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  if (!welfare.enabled || welfare.state !== "nudge" || done) return null;

  const tap = () => {
    if (busy) return;
    setBusy(true);
    setFailed(false);
    confirm().then(
      () => setDone(true),
      () => {
        setFailed(true);
        setBusy(false);
      },
    );
  };

  return (
    <section className="welfare" aria-label="Welfare">
      <p className="welfare-text">Are you OK?</p>
      {failed && (
        <p className="welfare-error" role="alert">
          Could not reach the hub. Try again.
        </p>
      )}
      <button
        type="button"
        className="welfare-ok"
        disabled={busy}
        onClick={tap}
      >
        I'm fine
      </button>
    </section>
  );
}
