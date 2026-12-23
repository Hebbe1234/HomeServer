import { dismissAlmanac, snoozeAlmanac } from "../../api/almanac";
import { confirmFact } from "../../api/facts";
import { AlmanacCard, ALMANAC_URGENT_DAYS, almanacCards } from "../../components/AlmanacCard";
import DarkLaunches from "../../components/DarkLaunches";
import { EditionCard } from "../../components/EditionCard";
import { GraveyardCard } from "../../components/GraveyardCard";
import { NightShiftCard } from "../../components/NightShiftCard";
import { NoteBudget, useNoteBudget, type BudgetNote } from "../../components/NoteBudget";
import { ReentryCard } from "../../components/ReentryCard";
import { StillTrueCard } from "../../components/StillTrueCard";
import { TrackedCard } from "../../components/TrackedCard";
import { TriageLink } from "../../components/TriageLink";
import { addDays, isoDate } from "../../format";
import { useAlmanac } from "../../hooks/useAlmanac";
import { useEdition } from "../../hooks/useEdition";
import { useEngagement } from "../../hooks/useEngagement";
import { useFacts } from "../../hooks/useFacts";
import { useGraveyard } from "../../hooks/useGraveyard";
import { useGuest } from "../../hooks/useGuest";
import { useNightShift } from "../../hooks/useNightShift";
import { useNow } from "../../hooks/useNow";
import { useReentry } from "../../hooks/useReentry";
import { useTriage } from "../../hooks/useTriage";
import { TopicPage } from "../TopicPage";

export default function UpkeepTopic() {
  const now = useNow();
  const { shown } = useGuest();
  const { edition } = useEdition();
  const graveyard = useGraveyard();
  const facts = useFacts();
  const almanac = useAlmanac();
  const triage = useTriage();
  const reentry = useReentry();
  const nightShift = useNightShift();
  const engagement = useEngagement();

  const budgetNotes: BudgetNote[] = [
    {
      id: "reentry",
      present: shown("reentry") && (reentry?.state === "before" || reentry?.state === "back"),
      urgent: true,
    },
    {
      id: "graveyard",
      present: shown("graveyard") && !!graveyard && graveyard.tasks.length > 0,
    },
    {
      id: "almanac",
      present: almanacCards(almanac).length > 0,
      urgent: almanacCards(almanac).some((i) => i.days_until <= ALMANAC_URGENT_DAYS),
    },
    { id: "facts", present: shown("facts") && !!facts && facts.due_count > 0 },
  ];
  const budget = useNoteBudget(budgetNotes, engagement);

  return (
    <TopicPage label="Housekeeping">
      {edition && (
        <div className="slot" data-slot="edition">
          <TrackedCard id="edition">
            <EditionCard edition={edition} />
          </TrackedCard>
        </div>
      )}
      {shown("night-shift") && (
        <TrackedCard id="night-shift">
          <NightShiftCard data={nightShift} />
        </TrackedCard>
      )}
      {shown("reentry") && budget.show("reentry") && (
        <TrackedCard id="reentry">
          <ReentryCard reentry={reentry} />
        </TrackedCard>
      )}
      {shown("triage") && <TriageLink triage={triage} />}
      {budget.show("almanac") && (
        <TrackedCard id="almanac">
          <AlmanacCard
            items={almanac}
            onDismiss={dismissAlmanac}
            onSnooze={(id, days) => snoozeAlmanac(id, addDays(isoDate(now), days))}
          />
        </TrackedCard>
      )}
      {shown("facts") && budget.show("facts") && (
        <TrackedCard id="facts">
          <StillTrueCard facts={facts} onConfirm={(key) => confirmFact(key)} />
        </TrackedCard>
      )}
      {shown("graveyard") && budget.show("graveyard") && (
        <TrackedCard id="graveyard">
          <GraveyardCard graveyard={graveyard} />
        </TrackedCard>
      )}
      <NoteBudget budget={budget} />
      {shown("sources") && <DarkLaunches />}
    </TopicPage>
  );
}
