import type { ReactNode } from "react";

import { applyPrefs } from "../../api/nightShiftPrefs";
import { plural } from "../../components/NightShiftCard";
import { AWAY_HREF } from "../../route";
import { LayoutPage } from "../LayoutPage";
import { useSectionGuest } from "../PageData";
import { DETAILS_PAGE, useAwayData } from "./useAway";
import { useHidden } from "./useHidden";
import { fmt } from "./words";

/** The page's word while there is nothing to draw: loading, unreachable, or nothing new. */
function Told() {
  const { data: all, failed } = useAwayData(DETAILS_PAGE);
  const hidden = useHidden();
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach While you were away
      </p>
    );
  }
  if (!all) return <p className="adm-sub">Loading…</p>;
  const data = applyPrefs(all, hidden);
  const empty = !data.shipped.length && !data.newRecords.length && !data.hiccups.length && !data.fieldWarnings.length;
  return empty ? <p className="adm-sub">Nothing new since you were last here.</p> : null;
}

function Totals() {
  const { data: all } = useAwayData(DETAILS_PAGE);
  return (
    <p className="adm-sub">
      <a href={AWAY_HREF}>Choose what to show</a>
      {all && ` · ${fmt(all.newRecords.reduce((a, n) => a + n.count, 0))} ${plural(2, "record")} in total`}
    </p>
  );
}

/** A guest is asked nothing about the owner, also when a public section was put on this page. */
function OwnerOnly({ children }: { children: ReactNode }) {
  return useSectionGuest().guestOn ? null : children;
}

/** Everything that changed since the owner was last here, grouped; the Day card only links here. */
export function AwayDetailsRoom() {
  return (
    <LayoutPage
      id={DETAILS_PAGE}
      className="night-shift-details"
      notice={
        <OwnerOnly>
          <Told />
        </OwnerOnly>
      }
      footer={
        <OwnerOnly>
          <Totals />
        </OwnerOnly>
      }
    />
  );
}

export function AwaySettingsRoom() {
  return <LayoutPage id="away" title="While you were away" />;
}
