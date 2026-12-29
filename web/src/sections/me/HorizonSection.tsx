import { useState } from "react";

import type { Horizon } from "../../api/horizon";
import { HorizonNote, whenText } from "../../components/HorizonNote";
import { isoDate } from "../../format";
import { useHorizon } from "../../hooks/useHorizon";
import { sectionHref } from "../../route";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";

const MEDIUM_PICKS = 3;
/** The card's own key for "dismissed today". */
const keyFor = (today: string) => `horizon-dismissed:${today}`;

interface Data {
  horizon: Horizon;
  today: string;
  storage: Pick<Storage, "getItem" | "setItem">;
}

function stored(key: string): boolean {
  try {
    return localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

function Mini({ data: { horizon } }: ViewProps<Data>) {
  const next = horizon.empty ? null : horizon.next;
  const pick = horizon.picks[0];
  return (
    <section className="mini-section" aria-label="Next to look forward to">
      <h2 className="mini-title">Look forward to</h2>
      {next ? (
        <>
          <p className="mini-line">{next.title}</p>
          <p className="mini-line">
            {whenText(next.date, next.days_until)}
            {next.days_until >= 2 && `, ${next.days_until} days`}
          </p>
        </>
      ) : (
        <>
          <p className="mini-line">Nothing planned for {horizon.empty_days} days</p>
          {pick && <p className="mini-line">Idea: {pick.title}</p>}
        </>
      )}
    </section>
  );
}

function Medium({ data: { horizon, today, storage } }: ViewProps<Data>) {
  const more = horizon.empty ? horizon.picks.length - MEDIUM_PICKS : 0;
  return (
    <>
      <HorizonNote
        horizon={{ ...horizon, picks: horizon.picks.slice(0, MEDIUM_PICKS) }}
        today={today}
        storage={storage}
      />
      {more > 0 && <a href={sectionHref("horizon")}>+{more} more ideas</a>}
    </>
  );
}

function Full({ data }: ViewProps<Data>) {
  return <HorizonNote horizon={data.horizon} today={data.today} storage={data.storage} />;
}

export default defineSection<Data>({
  use: () => {
    const horizon = useHorizon();
    const today = isoDate(useSectionNow());
    const [dismissed, setDismissed] = useState<string | null>(null);
    if (!horizon) return { data: null, relevant: false };
    // Passed to the card, so that a dismissal also reaches this hook and no empty frame stays.
    const storage: Data["storage"] = {
      getItem: (key) => localStorage.getItem(key),
      setItem: (key, value) => {
        setDismissed(key);
        localStorage.setItem(key, value);
      },
    };
    const key = keyFor(today);
    const nothingNew = horizon.empty && dismissed !== key && !stored(key);
    const somethingNext = !horizon.empty && horizon.next !== null;
    return {
      data: { horizon, today, storage },
      relevant: !horizon.calendar_stale && (somethingNext || nothingNew),
    };
  },
  Mini,
  Medium,
  Full,
});
