import { addWish, answerWish } from "../../api/coolingOff";
import { sayImFine } from "../../api/welfare";
import { BirthdayNote } from "../../components/BirthdayNote";
import { CircleNote } from "../../components/CircleNote";
import { GarminNote } from "../../components/GarminNote";
import { HorizonNote } from "../../components/HorizonNote";
import { NoteBudget, useNoteBudget, type BudgetNote } from "../../components/NoteBudget";
import { QuestCard } from "../../components/QuestCard";
import { RhythmNote } from "../../components/RhythmNote";
import { TrackedCard } from "../../components/TrackedCard";
import { TripwireNote } from "../../components/TripwireNote";
import { WeekMarginCard, hasWeekMargin, weekMarginDue } from "../../components/WeekMarginCard";
import { WelfareNote } from "../../components/WelfareNote";
import { WishNote } from "../../components/WishNote";
import { WorthItCard } from "../../components/WorthItCard";
import { isoDate } from "../../format";
import { useBirthdays } from "../../hooks/useBirthdays";
import { useCircle } from "../../hooks/useCircle";
import { useEngagement } from "../../hooks/useEngagement";
import { useGarmin } from "../../hooks/useGarmin";
import { useGuest } from "../../hooks/useGuest";
import { useHorizon } from "../../hooks/useHorizon";
import { useNow } from "../../hooks/useNow";
import { useQuest } from "../../hooks/useQuest";
import { useRhythms } from "../../hooks/useRhythms";
import { useToday } from "../../hooks/useToday";
import { useWeekMargin } from "../../hooks/useWeekMargin";
import { useWelfare } from "../../hooks/useWelfare";
import { useWishes } from "../../hooks/useWishes";
import { useWorthIt } from "../../hooks/useWorthIt";
import { TopicPage } from "../TopicPage";

export default function MeTopic() {
  const now = useNow();
  const { shown } = useGuest();
  // Fired tripwires ride on /today; this page only reads them from it.
  const { data } = useToday();
  const garmin = useGarmin();
  const { wishes, refresh: refreshWishes } = useWishes();
  const welfare = useWelfare();
  const birthdays = useBirthdays();
  const weekMargin = useWeekMargin();
  const quest = useQuest();
  const worthIt = useWorthIt();
  const horizon = useHorizon();
  const engagement = useEngagement();
  const rhythms = useRhythms();
  const circle = useCircle(now.getDay() === 0);

  const budgetNotes: BudgetNote[] = [
    { id: "week-margin", present: weekMarginDue(now) && hasWeekMargin(weekMargin) },
    { id: "garmin", present: !!garmin && shown("garmin") },
    {
      id: "birthday",
      present: !!birthdays && birthdays.length > 0 && shown("birthday"),
      urgent: !!birthdays?.some((b) => b.days_until <= 1),
    },
    {
      id: "horizon",
      present: !!horizon && !horizon.calendar_stale,
    },
    { id: "rhythms", present: shown("rhythms") && !!rhythms && rhythms.length > 0 },
    { id: "circle", present: shown("circle") && now.getDay() === 0 && !!circle },
  ];
  const budget = useNoteBudget(budgetNotes, engagement);

  return (
    <TopicPage label="Me">
      {shown("tripwires") && (
        <TrackedCard id="tripwires">
          <TripwireNote tripwires={data?.tripwires} />
        </TrackedCard>
      )}
      {weekMarginDue(now) && hasWeekMargin(weekMargin) && budget.show("week-margin") && (
        <div className="slot" data-slot="week-margin">
          <TrackedCard id="week-margin">
            <WeekMarginCard margin={weekMargin} now={now} />
          </TrackedCard>
        </div>
      )}
      <div className="slot" data-slot="garmin">
        {shown("garmin") && garmin && budget.show("garmin") && (
          <TrackedCard id="garmin">
            <GarminNote garmin={garmin} now={now} />
          </TrackedCard>
        )}
      </div>
      {shown("welfare") && welfare && welfare.enabled && welfare.state === "nudge" && (
        <div className="slot" data-slot="welfare">
          <TrackedCard id="welfare">
            <WelfareNote welfare={welfare} confirm={sayImFine} />
          </TrackedCard>
        </div>
      )}
      {shown("wish") && wishes && (
        <div className="slot" data-slot="wish">
          <WishNote wishes={wishes} add={addWish} answer={answerWish} refresh={refreshWishes} />
        </div>
      )}
      {shown("birthday") && birthdays && birthdays.length > 0 && budget.show("birthday") && (
        <div className="slot" data-slot="birthdays">
          <TrackedCard id="birthday">
            <BirthdayNote birthdays={birthdays} />
          </TrackedCard>
        </div>
      )}
      {budget.show("horizon") && (
        <TrackedCard id="horizon">
          <HorizonNote horizon={horizon} today={isoDate(now)} />
        </TrackedCard>
      )}
      <TrackedCard id="quest">
        <QuestCard state={quest} />
      </TrackedCard>
      {shown("worth-it") && (
        <TrackedCard id="worth-it">
          <WorthItCard card={worthIt} />
        </TrackedCard>
      )}
      {shown("rhythms") && budget.show("rhythms") && (
        <TrackedCard id="rhythms">
          <RhythmNote rhythms={rhythms} now={now} />
        </TrackedCard>
      )}
      {shown("circle") && budget.show("circle") && (
        <TrackedCard id="circle">
          <CircleNote line={circle} now={now} />
        </TrackedCard>
      )}
      <NoteBudget budget={budget} />
    </TopicPage>
  );
}
