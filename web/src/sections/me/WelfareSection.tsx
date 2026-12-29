import { useState } from "react";

import { sayImFine, type WelfareStatus } from "../../api/welfare";
import { WelfareNote } from "../../components/WelfareNote";
import { useWelfare } from "../../hooks/useWelfare";
import { defineSection, type ViewProps } from "../types";
import { useAnswered } from "../answered";

interface Data {
  welfare: WelfareStatus;
  confirm: () => Promise<WelfareStatus>;
}

function Mini({ data: { confirm } }: ViewProps<Data>) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const tap = () => {
    setBusy(true);
    setFailed(false);
    confirm().catch(() => {
      setFailed(true);
      setBusy(false);
    });
  };
  return (
    <section className="mini-section" aria-label="Welfare">
      <h2 className="mini-title">Welfare</h2>
      <p className="mini-line">Are you OK?</p>
      {failed && (
        <p className="welfare-error" role="alert">
          Could not reach the hub. Try again.
        </p>
      )}
      <button type="button" className="welfare-ok" disabled={busy} onClick={tap}>
        I'm fine
      </button>
    </section>
  );
}

function Card({ data }: ViewProps<Data>) {
  return <WelfareNote welfare={data.welfare} confirm={data.confirm} />;
}

export default defineSection<Data>({
  use: () => {
    const welfare = useWelfare();
    // A tap answers the statuses that had arrived by then; after a later poll the hub decides again.
    const [answered, addAnswer] = useAnswered("welfare");
    const [seen, setSeen] = useState({ welfare, taps: answered.size });
    if (seen.welfare !== welfare) setSeen({ welfare, taps: answered.size });
    const confirm = () =>
      sayImFine().then((status) => {
        addAnswer(String(answered.size));
        return status;
      });
    return {
      data: welfare ? { welfare, confirm } : null,
      relevant:
        welfare !== null && seen.taps === answered.size && welfare.enabled && welfare.state === "nudge",
    };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
