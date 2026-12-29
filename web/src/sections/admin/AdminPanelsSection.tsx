// TEMPORARY: the Admin panels that are not sections of their own yet, drawn as one. Convert each into
// its own section, then delete this file and its `admin-panels` catalog entry.
import { BoxPetHubCard } from "../../components/BoxPet";
import CirclePeople from "../../components/CirclePeople";
import DeadCards from "../../components/DeadCards";
import DeadSeries from "../../components/DeadSeries";
import FactsLedger from "../../components/FactsLedger";
import FieldWarnings from "../../components/FieldWarnings";
import IdeaAutopsy from "../../components/IdeaAutopsy";
import Papercuts from "../../components/Papercuts";
import PruningReview from "../../components/PruningReview";
import Retyped from "../../components/Retyped";
import ShipClockPanel from "../../components/ShipClockPanel";
import TapTags from "../../components/TapTags";
import TasteLedger from "../../components/TasteLedger";
import UnblockDesk from "../../components/UnblockDesk";
import WishGaps from "../../components/WishGaps";
import { sectionHref } from "../../route";
import { defineSection } from "../types";

function Full() {
  return (
    <>
      <BoxPetHubCard />
      <FieldWarnings />
      <FactsLedger />
      <DeadSeries />
      <DeadCards />
      <WishGaps />
      <Papercuts />
      <TapTags />
      <PruningReview />
      <IdeaAutopsy />
      <Retyped />
      <CirclePeople />
      <UnblockDesk />
      <ShipClockPanel />
      <TasteLedger />
    </>
  );
}

function Short() {
  return (
    <section className="mini-section" aria-label="Admin panels">
      <h2 className="mini-title">Admin panels</h2>
      <p className="mini-line">
        <a href={sectionHref("admin-panels")}>All admin panels</a>
      </p>
    </section>
  );
}

export default defineSection<true>({
  use: () => ({ data: true, relevant: true }),
  Mini: Short,
  Medium: Short,
  Full,
});
