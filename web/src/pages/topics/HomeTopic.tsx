import { ArrShelfNote, arrDiskText, arrShelfText } from "../../components/ArrShelfNote";
import { BoxPetSlot } from "../../components/BoxPet";
import { CommuteNote } from "../../components/CommuteNote";
import {
  FilmNightCard,
  visibleFilmNightText,
  visibleStreamingText,
} from "../../components/FilmNightCard";
import { NoteBudget, useNoteBudget, type BudgetNote } from "../../components/NoteBudget";
import { PocketCard } from "../../components/PocketCard";
import { PriceCard } from "../../components/PriceCard";
import { ShippedCard, hasShipped, shippedDue } from "../../components/ShippedCard";
import { TrackedCard } from "../../components/TrackedCard";
import { useArrShelf } from "../../hooks/useArrShelf";
import { useCommute } from "../../hooks/useCommute";
import { useEngagement } from "../../hooks/useEngagement";
import { useFilmNight } from "../../hooks/useFilmNight";
import { useFuel } from "../../hooks/useFuel";
import { useGuest } from "../../hooks/useGuest";
import { useNow } from "../../hooks/useNow";
import { usePocket } from "../../hooks/usePocket";
import { usePrices } from "../../hooks/usePrices";
import { useShelfTrim } from "../../hooks/useShelfTrim";
import { useShipped } from "../../hooks/useShipped";
import { useStreamingNow } from "../../hooks/useStreamingNow";
import { inPocketWindow } from "../../pocket";
import { TopicPage } from "../TopicPage";

export default function HomeTopic() {
  const now = useNow();
  const { shown } = useGuest();
  const prices = usePrices();
  const fuel = useFuel();
  const commute = useCommute();
  const pocket = usePocket();
  const filmNight = useFilmNight();
  const streamingNow = useStreamingNow();
  const arrShelf = useArrShelf();
  const shelfTrim = useShelfTrim();
  const { shipped, dismiss: dismissShipped } = useShipped();
  const engagement = useEngagement();

  const hasFilmNight =
    visibleFilmNightText(filmNight, now) !== null ||
    visibleStreamingText(streamingNow, now) !== null;
  const budgetNotes: BudgetNote[] = [
    { id: "price", present: !!(prices || fuel) },
    { id: "commute", present: !!commute && commute.directions.length > 0 },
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
      {(prices || fuel) && budget.show("price") && (
        <div className="slot" data-slot="prices">
          <TrackedCard id="price">
            <PriceCard prices={prices} fuel={fuel} now={now} />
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
      {hasFilmNight && budget.show("film-night") && (
        <div className="slot" data-slot="film-night">
          <TrackedCard id="film-night">
            <FilmNightCard filmNight={filmNight} streaming={streamingNow} now={now} />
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
      {shippedDue(now) && hasShipped(shipped) && budget.show("shipped") && (
        <div className="slot" data-slot="shipped">
          <TrackedCard id="shipped">
            <ShippedCard shipped={shipped} now={now} onDismiss={dismissShipped} />
          </TrackedCard>
        </div>
      )}
      <div className="slot" data-slot="pet">
        <BoxPetSlot />
      </div>
      <NoteBudget budget={budget} />
    </TopicPage>
  );
}
