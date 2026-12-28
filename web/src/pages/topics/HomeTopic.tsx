import { ArrShelfNote, arrDiskText, arrShelfText } from "../../components/ArrShelfNote";
import { CommuteNote } from "../../components/CommuteNote";
import { DetourCard, detourLine } from "../../components/DetourCard";
import {
  FilmNightCard,
  visibleFilmNightText,
  visibleStreamingText,
} from "../../components/FilmNightCard";
import { NoteBudget, useNoteBudget, type BudgetNote } from "../../components/NoteBudget";
import { DinnerLine } from "../../components/DinnerLine";
import { SealedCard } from "../../components/SealedCard";
import { StockpileLine } from "../../components/StockpileLine";
import { PocketCard } from "../../components/PocketCard";
import { ShippedCard, hasShipped, shippedDue } from "../../components/ShippedCard";
import { TrackedCard } from "../../components/TrackedCard";
import { useArrShelf } from "../../hooks/useArrShelf";
import { useCommute } from "../../hooks/useCommute";
import { useDetours } from "../../hooks/useDetours";
import { useEngagement } from "../../hooks/useEngagement";
import { useContrarian } from "../../hooks/useContrarian";
import { useFilmNight } from "../../hooks/useFilmNight";
import { useGuest } from "../../hooks/useGuest";
import { useMealsToday } from "../../hooks/useMealsToday";
import { useNow } from "../../hooks/useNow";
import { usePocket } from "../../hooks/usePocket";
import { useSealed } from "../../hooks/useSealed";
import { useShelfTrim } from "../../hooks/useShelfTrim";
import { useShipped } from "../../hooks/useShipped";
import { useStockpile } from "../../hooks/useStockpile";
import { useStreamingNow } from "../../hooks/useStreamingNow";
import { inPocketWindow } from "../../pocket";
import { MEALS_HREF, SHIPPED_HREF } from "../../route";
import { TopicPage } from "../TopicPage";

export default function HomeTopic() {
  const now = useNow();
  const { shown, guestOn } = useGuest();
  const { sealed, act: actOnSealed, rate: rateSealed } = useSealed();
  const commute = useCommute();
  const detours = useDetours();
  const pocket = usePocket();
  const filmNight = useFilmNight();
  const contrarian = useContrarian();
  const streamingNow = useStreamingNow();
  const arrShelf = useArrShelf();
  const shelfTrim = useShelfTrim();
  const { stockpile, add: addStockpile, undo: undoStockpile } = useStockpile();
  const { shipped, dismiss: dismissShipped } = useShipped();
  const engagement = useEngagement();
  const meals = useMealsToday();

  const hasFilmNight =
    visibleFilmNightText(filmNight, now) !== null ||
    visibleStreamingText(streamingNow, now) !== null;
  const budgetNotes: BudgetNote[] = [
    { id: "commute", present: !!commute && commute.directions.length > 0 },
    { id: "detour", present: detourLine(detours) !== null },
    { id: "film-night", present: hasFilmNight },
    {
      id: "arr-shelf",
      present: !!arrShelfText(arrShelf) || !!arrDiskText(arrShelf),
      urgent: !!arrDiskText(arrShelf),
    },
    { id: "shipped", present: shippedDue(now) && hasShipped(shipped) },
  ];
  const budget = useNoteBudget(budgetNotes, engagement);

  return (
    <TopicPage label="Today & home">
      {shown("pocket") && inPocketWindow(pocket, now) && (
        <div className="slot" data-slot="pocket">
          <TrackedCard id="pocket">
            <PocketCard pocket={pocket} now={now} />
          </TrackedCard>
        </div>
      )}
      {sealed !== null && (
        <div className="slot" data-slot="sealed">
          <TrackedCard id="sealed">
            <SealedCard sealed={sealed} now={now} guest={guestOn} onAct={actOnSealed} onRate={rateSealed} />
          </TrackedCard>
        </div>
      )}
      {commute && commute.directions.length > 0 && budget.show("commute") && (
        <div className="slot" data-slot="commute">
          <TrackedCard id="commute">
            <CommuteNote commute={commute} now={now} />
          </TrackedCard>
        </div>
      )}
      {detourLine(detours) !== null && budget.show("detour") && (
        <div className="slot" data-slot="detour">
          <TrackedCard id="detour">
            <DetourCard detours={detours} />
          </TrackedCard>
        </div>
      )}
      {hasFilmNight && budget.show("film-night") && (
        <div className="slot" data-slot="film-night">
          <TrackedCard id="film-night">
            <FilmNightCard filmNight={filmNight} streaming={streamingNow} contrarian={contrarian} now={now} />
          </TrackedCard>
        </div>
      )}
      {budget.show("arr-shelf") && (
        <div className="slot" data-slot="arr-shelf">
          <TrackedCard id="arr-shelf">
            <ArrShelfNote shelf={arrShelf} trim={shelfTrim} />
          </TrackedCard>
        </div>
      )}
      {(stockpile?.offer || (stockpile?.added.length ?? 0) > 0) && (
        <div className="slot" data-slot="stockpile">
          <TrackedCard id="stockpile">
            <StockpileLine stockpile={stockpile} onAdd={addStockpile} onUndo={undoStockpile} />
          </TrackedCard>
        </div>
      )}
      {shippedDue(now) && hasShipped(shipped) && budget.show("shipped") && (
        <div className="slot" data-slot="shipped">
          <TrackedCard id="shipped">
            <ShippedCard shipped={shipped} now={now} onDismiss={dismissShipped} />
          </TrackedCard>
        </div>
      )}
      {shown("meals") && (
        <div className="slot" data-slot="meals">
          <TrackedCard id="meals">
            <DinnerLine meals={meals} />
          </TrackedCard>
        </div>
      )}
      <nav className="topic-more" aria-label="More on this page">
        <a className="topic-more-link" href={MEALS_HREF}>
          Meal plan
        </a>
        <a className="topic-more-link" href={SHIPPED_HREF}>
          Shipped log
        </a>
      </nav>
      <NoteBudget budget={budget} />
    </TopicPage>
  );
}
