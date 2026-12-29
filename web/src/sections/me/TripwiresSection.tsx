import { useState } from "react";

import { TripwireNote } from "../../components/TripwireNote";
import type { FiredTripwire } from "../../api/tripwires";
import { useLatchedTripwires, type ShownTripwires } from "../../hooks/useLatchedTripwires";
import { useInPreview, useSectionNow, useTodayData } from "../PageData";
import { defineSection, type ViewProps } from "../types";

/** Shared by all copies: a shown firing does not vanish on the next page (for up to a day). */
export const shownTripwires: ShownTripwires = new Map();

/** Nothing to tell the hub: the section has done so already, or this is only a preview. */
const tellNobody = () => {};

function Card({ data }: ViewProps<FiredTripwire[]>) {
  // The card holds on to what it was given: start it afresh when a firing is dropped or added.
  const key = data.map((t) => `${t.id}@${t.fired_at}`).join();
  return <TripwireNote key={key} tripwires={data} onShown={tellNobody} />;
}

export default defineSection<FiredTripwire[]>({
  use: () => {
    const { data } = useTodayData();
    const now = useSectionNow().getTime();
    const sent = data ? (data.tripwires ?? []) : undefined;
    const preview = useInPreview();
    // A preview works on a copy: what it noted as shown, the real section would never report.
    const [shared] = useState(() => (preview ? new Map(shownTripwires) : shownTripwires));
    const latched = useLatchedTripwires(sent, preview ? tellNobody : undefined, shared, now);
    return { data: data || latched.length > 0 ? latched : null, relevant: latched.length > 0 };
  },
  Mini: ({ data }) => (
    <section className="mini-section" aria-label="You asked me to watch">
      <h2 className="mini-title">You asked me to watch</h2>
      {data.slice(0, 2).map((t) => (
        <p key={`${t.id}@${t.fired_at}`} className="mini-line">
          {t.text}
          {t.fired_value !== null && ` (${t.fired_value})`}
        </p>
      ))}
      {data.length > 2 && <p className="mini-line">+{data.length - 2} more</p>}
    </section>
  ),
  Medium: Card,
  Full: Card,
});
