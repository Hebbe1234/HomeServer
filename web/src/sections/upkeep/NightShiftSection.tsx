import { beginSession } from "../../api/awaySession";
import type { NightShift } from "../../api/nightShift";
import { applyPrefs } from "../../api/nightShiftPrefs";
import { NightShiftCard, summary } from "../../components/NightShiftCard";
import { useNightShift } from "../../hooks/useNightShift";
import { AWAY_DETAILS_HREF } from "../../route";
import { useHidden } from "../away/useHidden";
import { defineSection, type ViewProps } from "../types";
import { markHandled, useHandled } from "./handled";

/**
 * One absence, named by when the screen was last used before it. It stays the same for every poll of
 * that away session and differs for the next one. (The answer's `until` moves at each poll.)
 */
const keyOfAbsence = () => `night-shift:${beginSession().since}`;

function Mini({ data }: ViewProps<NightShift>) {
  const troubled = Array.from(new Set(data.hiccups.filter((h) => !h.recovered).map((h) => h.page)));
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
  return <NightShiftCard data={data} onDismiss={() => markHandled(keyOfAbsence(), null)} />;
}

export default defineSection<NightShift>({
  use: () => {
    // Asked for always, so that "not away" reads as nothing to show and not as no answer.
    const all = useNightShift({ always: true });
    // Decided once per page load and remembered there, as for today's card.
    const { away } = beginSession();
    const handled = useHandled();
    const hidden = useHidden();
    const data = all && applyPrefs(all, hidden);
    return { data, relevant: away && !handled.has(keyOfAbsence()) && !!data && summary(data) !== "" };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
