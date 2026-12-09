import { useEffect, useState } from "react";

import { fetchShipWhatIf, type ShipWhatIf } from "../api/shipClock";

/** "Approving N ideas moves the ship clock from A to B"; hidden when the hub has no band yet. */
export default function ShipWhatIfMarker({ ideas }: { ideas: number }) {
  const [preview, setPreview] = useState<ShipWhatIf | null>(null);

  useEffect(() => {
    if (ideas < 1) return;
    const c = new AbortController();
    fetchShipWhatIf(ideas, c.signal).then(setPreview, () => {
      // Not available (old hub): the marker stays hidden.
    });
    return () => c.abort();
  }, [ideas]);

  if (ideas < 1 || !preview || preview.ideas !== ideas || preview.after.status === "not_enough_data") return null;
  return (
    <p className="adm-sub ship-whatif" aria-label="Ship clock if approved">
      Now: {preview.before.message} If approved: {preview.after.message}
    </p>
  );
}
