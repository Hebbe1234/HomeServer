import { useCallback, useEffect, useState, type ReactNode } from "react";

import type { Engagement } from "../api/uiEngagement";
import { NoteBudget, useNoteBudget } from "../components/NoteBudget";
import { useEngagement } from "../hooks/useEngagement";
import { placementsIn, useLayoutContext } from "../hooks/useLayout";
import { viewFor, type AreaId, type Placement } from "./layout";
import { PageAreaContext } from "./PageData";
import { SectionHost } from "./SectionHost";
import type { SectionMeta } from "./types";

/** How many sections of an area load without waiting to be scrolled near. A foldable area never waits. */
const EAGER = 8;

/** Sections that share a row when they are next to each other on their own page (styles: .ynab-pair). */
const PAIRS = [{ area: "ynab", sections: ["ynab-accounts", "ynab-upcoming"], className: "ynab-pair" }];

interface Entry {
  meta: SectionMeta;
  placement: Placement;
}

interface Presence {
  present: boolean;
  urgent: boolean;
}

/** A component, so that engagement is asked for only where something can fold. */
function EngagementPoller({ onAnswer }: { onAnswer: (engagement: Engagement | null) => void }) {
  const engagement = useEngagement();
  useEffect(() => onAnswer(engagement), [engagement, onAnswer]);
  return null;
}

/** The sections of one area, in their saved order. Must be inside LayoutProvider and PageData. */
export function Area({ area, foldable = false }: { area: AreaId; foldable?: boolean }) {
  const { doc, catalog } = useLayoutContext();
  const view = viewFor(area);
  const entries: Entry[] = [];
  for (const placement of placementsIn(doc, area)) {
    const meta = catalog.find((m) => m.id === placement.section);
    if (meta && !entries.some((e) => e.meta === meta)) entries.push({ meta, placement });
  }
  const candidates = foldable ? entries.filter((e) => e.meta.folds && !e.placement.placed) : [];

  const [presence, setPresence] = useState<Record<string, Presence | undefined>>({});
  const report = useCallback((id: string, present: boolean, urgent: boolean) => {
    setPresence((old) =>
      old[id]?.present === present && old[id]?.urgent === urgent ? old : { ...old, [id]: { present, urgent } },
    );
  }, []);
  const [engagement, setEngagement] = useState<Engagement | null>(null);
  const budget = useNoteBudget(
    candidates.map(({ meta }) => ({
      id: meta.id,
      present: presence[meta.id]?.present ?? false,
      urgent: presence[meta.id]?.urgent ?? false,
    })),
    candidates.length > 0 ? engagement : null,
  );

  const draw = (entry: Entry, index: number) => (
    <SectionHost
      key={entry.meta.id}
      meta={entry.meta}
      view={view}
      always={entry.placement.always}
      folded={candidates.includes(entry) && !budget.show(entry.meta.id)}
      // The note budget must see every section, or "More" would change while scrolling.
      defer={!foldable && index >= EAGER}
      onState={report}
    />
  );

  const rows: ReactNode[] = [];
  for (let i = 0; i < entries.length; i++) {
    const first = entries[i]!;
    const second = entries[i + 1];
    const pair = PAIRS.find(
      (p) => p.area === area && second && [first, second].every((e) => p.sections.includes(e.meta.id)),
    );
    if (pair && second) {
      rows.push(
        <div key={pair.className} className={pair.className}>
          {draw(first, i)}
          {draw(second, i + 1)}
        </div>,
      );
      i++;
    } else {
      rows.push(draw(first, i));
    }
  }

  return (
    <PageAreaContext.Provider value={area}>
      {rows}
      {candidates.length > 0 && <EngagementPoller onAnswer={setEngagement} />}
      <NoteBudget budget={budget} />
    </PageAreaContext.Provider>
  );
}
