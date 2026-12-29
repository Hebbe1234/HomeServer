import { useState } from "react";

import { beginSession } from "../../api/awaySession";
import type { NightShift } from "../../api/nightShift";
import { applyPrefs, readHidden } from "../../api/nightShiftPrefs";
import { NightShiftCard, summary } from "../../components/NightShiftCard";
import { useNightShift } from "../../hooks/useNightShift";
import { AWAY_DETAILS_HREF } from "../../route";
import { defineSection, type ViewProps } from "../types";
import { markHandled, useHandled } from "./handled";

const KEY = "night-shift";

function Mini({ data }: ViewProps<NightShift>) {
  const troubled = Array.from(new Set(data.hiccups.map((h) => h.page)));
  return (
    <section className="mini-section" aria-label="While you were away">
      <h2 className="mini-title">While you were away</h2>
      <p className="mini-line">{summary(data)}</p>
      {troubled.length > 0 && <p className="mini-line">Trouble: {troubled.join(", ")}</p>}
      <p className="mini-line">
        <a href={AWAY_DETAILS_HREF}>Details</a>
      </p>
    </section>
  );
}

function Card({ data }: ViewProps<NightShift>) {
  return <NightShiftCard data={data} onDismiss={() => markHandled(KEY)} />;
}

export default defineSection<NightShift>({
  use: () => {
    // Asked for always, so that "not away" reads as nothing to show and not as no answer.
    const all = useNightShift({ always: true });
    const [away] = useState(() => beginSession().away);
    const handled = useHandled();
    const data = all && applyPrefs(all, readHidden());
    return { data, relevant: away && !handled.has(KEY) && !!data && summary(data) !== "" };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
