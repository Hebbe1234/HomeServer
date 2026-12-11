import { BridgeDayNote } from "../../components/BridgeDayNote";
import { FjordNote } from "../../components/FjordNote";
import { FreshAirNote } from "../../components/FreshAirNote";
import { LightNote } from "../../components/LightNote";
import { MeterNote, meterVisible } from "../../components/MeterNote";
import { NatureNote } from "../../components/NatureNote";
import { NoteBudget, useNoteBudget, type BudgetNote } from "../../components/NoteBudget";
import { NoveltyNote } from "../../components/NoveltyNote";
import { SkyNote } from "../../components/SkyNote";
import { SunPatchNote } from "../../components/SunPatchNote";
import { TrackedCard } from "../../components/TrackedCard";
import { UnusualNote, unusualFor } from "../../components/UnusualNote";
import { isoDate } from "../../format";
import { useBridgeDays } from "../../hooks/useBridgeDays";
import { useEngagement } from "../../hooks/useEngagement";
import { useFjord } from "../../hooks/useFjord";
import { useFreshAir } from "../../hooks/useFreshAir";
import { useLight } from "../../hooks/useLight";
import { useMeter } from "../../hooks/useMeter";
import { useNature } from "../../hooks/useNature";
import { useNovelty } from "../../hooks/useNovelty";
import { useNow } from "../../hooks/useNow";
import { useSky } from "../../hooks/useSky";
import { useSunPatch } from "../../hooks/useSunPatch";
import { useWeatherUnusual } from "../../hooks/useWeatherUnusual";
import { TopicPage } from "../TopicPage";

export default function OutdoorsTopic() {
  const now = useNow();
  const freshAir = useFreshAir();
  const light = useLight();
  const sunPatch = useSunPatch();
  const bridgeDays = useBridgeDays();
  const nature = useNature();
  const novelty = useNovelty();
  const fjord = useFjord();
  const meter = useMeter();
  const unusualDays = useWeatherUnusual();
  // The Day screen matched the selected day's date; here it is always today (offset 0).
  const unusual = unusualFor(unusualDays, isoDate(now));
  const sky = useSky();
  const engagement = useEngagement();

  const budgetNotes: BudgetNote[] = [
    { id: "fresh-air", present: !!freshAir?.text },
    { id: "light", present: light?.status === "slot" },
    { id: "sun-patch", present: !!sunPatch?.text },
    { id: "bridge-day", present: !!bridgeDays?.line },
    { id: "nature", present: !!nature?.note },
    { id: "novelty", present: !!novelty?.note },
    { id: "unusual", present: !!unusual },
    { id: "fjord", present: !!fjord?.unusual && fjord.status === "ok" && !!fjord.line },
    { id: "meter", present: meterVisible(meter) },
    { id: "sky", present: !!sky },
  ];
  const budget = useNoteBudget(budgetNotes, engagement);

  return (
    <TopicPage label="Outdoors">
      {freshAir?.text && budget.show("fresh-air") && (
        <div className="slot" data-slot="fresh-air">
          <TrackedCard id="fresh-air">
            <FreshAirNote freshAir={freshAir} />
          </TrackedCard>
        </div>
      )}
      {light?.status === "slot" && budget.show("light") && (
        <div className="slot" data-slot="light">
          <TrackedCard id="light">
            <LightNote light={light} />
          </TrackedCard>
        </div>
      )}
      {sunPatch?.text && budget.show("sun-patch") && (
        <div className="slot" data-slot="sun-patch">
          <TrackedCard id="sun-patch">
            <SunPatchNote sunPatch={sunPatch} />
          </TrackedCard>
        </div>
      )}
      {bridgeDays?.line && budget.show("bridge-day") && (
        <div className="slot" data-slot="bridge-day">
          <TrackedCard id="bridge-day">
            <BridgeDayNote bridgeDays={bridgeDays} />
          </TrackedCard>
        </div>
      )}
      {nature?.note && budget.show("nature") && (
        <div className="slot" data-slot="nature">
          <TrackedCard id="nature">
            <NatureNote nature={nature} />
          </TrackedCard>
        </div>
      )}
      {novelty?.note && budget.show("novelty") && (
        <div className="slot" data-slot="novelty">
          <TrackedCard id="novelty">
            <NoveltyNote novelty={novelty} />
          </TrackedCard>
        </div>
      )}
      {unusual && budget.show("unusual") && (
        <div className="slot" data-slot="unusual">
          <TrackedCard id="unusual">
            <UnusualNote unusual={unusual} />
          </TrackedCard>
        </div>
      )}
      {fjord?.unusual && fjord.status === "ok" && fjord.line && budget.show("fjord") && (
        <div className="slot" data-slot="fjord">
          <TrackedCard id="fjord">
            <FjordNote fjord={fjord} />
          </TrackedCard>
        </div>
      )}
      {meterVisible(meter) && budget.show("meter") && (
        <div className="slot" data-slot="meter">
          <TrackedCard id="meter">
            <MeterNote meter={meter} />
          </TrackedCard>
        </div>
      )}
      {sky && budget.show("sky") && (
        <div className="slot" data-slot="sky">
          <TrackedCard id="sky">
            <SkyNote sky={sky} />
          </TrackedCard>
        </div>
      )}
      <NoteBudget budget={budget} />
    </TopicPage>
  );
}
