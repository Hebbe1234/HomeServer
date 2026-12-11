import { useCallback, useEffect, useRef, useState } from "react";

import { completeTask } from "./api/complete";
import { setGuestMode, type Guest } from "./api/guestMode";
import type { DayItem } from "./api/today";
import { GuestChip } from "./components/GuestChip";
import { GuestFace } from "./components/GuestFace";
import { guestPlan, isPrivateCard } from "./sensitivity";
import { AttentionLine } from "./components/AttentionLine";
import { BriefCard } from "./components/BriefCard";
import { GraveyardCard } from "./components/GraveyardCard";
import { AlmanacCard, ALMANAC_URGENT_DAYS, almanacCards } from "./components/AlmanacCard";
import { dismissAlmanac, snoozeAlmanac } from "./api/almanac";
import { useAlmanac } from "./hooks/useAlmanac";
import { StillTrueCard } from "./components/StillTrueCard";
import { confirmFact } from "./api/facts";
import { useFacts } from "./hooks/useFacts";
import { QuestCard } from "./components/QuestCard";
import { WorthItCard } from "./components/WorthItCard";
import { NightShiftCard } from "./components/NightShiftCard";
import { ReentryCard } from "./components/ReentryCard";
import { CircleNote } from "./components/CircleNote";
import { RhythmNote } from "./components/RhythmNote";
import { Clock } from "./components/Clock";
import { DayNav, MAX_DAY_OFFSET } from "./components/DayNav";
import { saveCheckin } from "./api/checkin";
import { addWish, answerWish } from "./api/coolingOff";
import { sayImFine } from "./api/welfare";
import { CheckinNote } from "./components/CheckinNote";
import { WishNote } from "./components/WishNote";
import { WelfareNote } from "./components/WelfareNote";
import {
  ArrShelfNote,
  arrDiskText,
  arrShelfText,
} from "./components/ArrShelfNote";
import { HealthNote } from "./components/HealthNote";
import { HubBanner } from "./components/HubBanner";
import { PriceCard } from "./components/PriceCard";
import { BirthdayNote } from "./components/BirthdayNote";
import { GarminNote } from "./components/GarminNote";
import { CommuteNote } from "./components/CommuteNote";
import {
  FilmNightCard,
  visibleFilmNightText,
  visibleStreamingText,
} from "./components/FilmNightCard";
import { FreshAirNote } from "./components/FreshAirNote";
import { BridgeDayNote } from "./components/BridgeDayNote";
import { PocketCard } from "./components/PocketCard";
import { inPocketWindow } from "./pocket";
import { usePocket } from "./hooks/usePocket";
import { LightNote } from "./components/LightNote";
import { SunPatchNote } from "./components/SunPatchNote";
import { NatureNote } from "./components/NatureNote";
import { FjordNote } from "./components/FjordNote";
import { MeterNote, meterVisible } from "./components/MeterNote";
import { UnusualNote, unusualFor } from "./components/UnusualNote";
import { ShippedCard, hasShipped, shippedDue } from "./components/ShippedCard";
import { WeekMarginCard, hasWeekMargin, weekMarginDue } from "./components/WeekMarginCard";
import { NoveltyNote } from "./components/NoveltyNote";
import { SearchBox } from "./components/SearchBox";
import { SkyNote } from "./components/SkyNote";
import { LibraryNote } from "./components/LibraryNote";
import { ItemDetails } from "./components/ItemDetails";
import { SourceNotes } from "./components/SourceNotes";
import { SourcesRow } from "./components/SourcesRow";
import { TopicLinks } from "./components/TopicLinks";
import { TopicRoute } from "./pages/TopicRoute";
import { Timeline } from "./components/Timeline";
import { TomorrowPreview } from "./components/TomorrowPreview";
import { TrackedCard } from "./components/TrackedCard";
import { WeatherNote } from "./components/WeatherNote";
import { addDays, formatDate, isoDate } from "./format";
import { useAutoReload } from "./hooks/useAutoReload";
import AccessPage from "./pages/AccessPage";
import NightShiftDetailsPage from "./pages/NightShiftDetailsPage";
import NightShiftSettingsPage from "./pages/NightShiftSettingsPage";
import AdminPage from "./pages/AdminPage";
import BacklogPage from "./pages/BacklogPage";
import InboxPage from "./pages/InboxPage";
import EditionPage from "./pages/EditionPage";
import { EditionCard } from "./components/EditionCard";
import { useEdition } from "./hooks/useEdition";
import TriagePage from "./pages/TriagePage";
import { TriageLink } from "./components/TriageLink";
import { useTriage } from "./hooks/useTriage";
import {
  readOpenedDay,
  rememberOpened,
  shouldAutoOpenTriage,
} from "./triageGate";
import { PapercutButton } from "./components/PapercutButton";
import { AdminLink } from "./components/AdminLink";
import { getSourcePage } from "./pages/registry";
import { markSeen } from "./sourceSeen";
import { TRIAGE_HREF, useEscapeToDay, useRoute, type Route } from "./route";
import { NotFoundPage } from "./components/SourcePage";
import { useCheckins } from "./hooks/useCheckins";
import { useWishes } from "./hooks/useWishes";
import { useWelfare } from "./hooks/useWelfare";
import { useAttention } from "./hooks/useAttention";
import { useBrief } from "./hooks/useBrief";
import { useCommute } from "./hooks/useCommute";
import { useArrShelf } from "./hooks/useArrShelf";
import { useShelfTrim } from "./hooks/useShelfTrim";
import { useShipped } from "./hooks/useShipped";
import { useFilmNight } from "./hooks/useFilmNight";
import { useStreamingNow } from "./hooks/useStreamingNow";
import { useFreshAir } from "./hooks/useFreshAir";
import { useBridgeDays } from "./hooks/useBridgeDays";
import { useLight } from "./hooks/useLight";
import { useSunPatch } from "./hooks/useSunPatch";
import { useNature } from "./hooks/useNature";
import { useFjord } from "./hooks/useFjord";
import { useMeter } from "./hooks/useMeter";
import { useWeatherUnusual } from "./hooks/useWeatherUnusual";
import { useWeekMargin } from "./hooks/useWeekMargin";
import { useNovelty } from "./hooks/useNovelty";
import { useSky } from "./hooks/useSky";
import { useFuel } from "./hooks/useFuel";
import { useBirthdays } from "./hooks/useBirthdays";
import { useGarmin } from "./hooks/useGarmin";
import { useLibrary } from "./hooks/useLibrary";
import { useSourceBadges } from "./hooks/useSourceBadges";
import { useServerHealth } from "./hooks/useServerHealth";
import { usePrices } from "./hooks/usePrices";
import { useGraveyard } from "./hooks/useGraveyard";
import { useQuest } from "./hooks/useQuest";
import { useWorthIt } from "./hooks/useWorthIt";
import { useNewSources } from "./hooks/useNewSources";
import { useNightShift } from "./hooks/useNightShift";
import { useReentry } from "./hooks/useReentry";
import {
  NoteBudget,
  useNoteBudget,
  type BudgetNote,
} from "./components/NoteBudget";
import { useEngagement } from "./hooks/useEngagement";
import { useHorizon } from "./hooks/useHorizon";
import { TripwireNote } from "./components/TripwireNote";
import { HorizonNote } from "./components/HorizonNote";
import { useCircle } from "./hooks/useCircle";
import { useRhythms } from "./hooks/useRhythms";
import { useNow } from "./hooks/useNow";
import { useToday } from "./hooks/useToday";
import { useWeather } from "./hooks/useWeather";

function without(set: ReadonlySet<string>, key: string): ReadonlySet<string> {
  const next = new Set(set);
  next.delete(key);
  return next;
}

function DayScreen() {
  const [offset, setOffset] = useState(0);
  const now = useNow();
  // Offset 0 is the hub's own today (no date parameter); later days are today's date plus offset.
  const { data, error, lastGoodAt, refetch } = useToday(
    offset === 0 ? undefined : addDays(isoDate(now), offset),
  );
  const library = useLibrary();
  const garmin = useGarmin();
  const checkins = useCheckins();
  const { wishes, refresh: refreshWishes } = useWishes();
  const welfare = useWelfare();
  const birthdays = useBirthdays();
  const serverHealth = useServerHealth();
  const prices = usePrices();
  const fuel = useFuel();
  const commute = useCommute();
  const pocket = usePocket();
  const filmNight = useFilmNight();
  const streamingNow = useStreamingNow();
  const arrShelf = useArrShelf();
  const shelfTrim = useShelfTrim();
  const { shipped, dismiss: dismissShipped } = useShipped();
  const freshAir = useFreshAir();
  const light = useLight();
  const sunPatch = useSunPatch();
  const bridgeDays = useBridgeDays();
  const nature = useNature();
  const novelty = useNovelty();
  const fjord = useFjord();
  const meter = useMeter();
  const unusualDays = useWeatherUnusual();
  const unusual = offset === 0 ? unusualFor(unusualDays, data?.date) : null;
  const { edition } = useEdition();
  const weekMargin = useWeekMargin();
  const sky = useSky();
  const brief = useBrief();
  const attention = useAttention();
  const graveyard = useGraveyard();
  const facts = useFacts();
  const almanac = useAlmanac();
  const triage = useTriage();
  const quest = useQuest();
  const worthIt = useWorthIt();
  const reentry = useReentry();
  const horizon = useHorizon();
  const engagement = useEngagement();
  const nightShift = useNightShift();
  const rhythms = useRhythms();
  const circle = useCircle(now.getDay() === 0);
  const badges = useSourceBadges();
  const newSources = useNewSources(
    (badges ?? [])
      .filter((b) => b.enabled && getSourcePage(b.id) !== undefined)
      .map((b) => b.id),
  );
  const liveWeather = useWeather();
  // From the set evening time the triage opens by itself, once per day; back returns here.
  const triageDue =
    offset === 0 &&
    triage !== null &&
    shouldAutoOpenTriage(
      now,
      triage.triggerTime,
      triage.tasks.length,
      readOpenedDay(),
    );
  useEffect(() => {
    if (!triageDue) return;
    rememberOpened(new Date());
    window.location.hash = TRIAGE_HREF;
  }, [triageDue]);
  const [opened, setOpened] = useState<DayItem | null>(null);
  const [leaving, setLeaving] = useState<ReadonlySet<string>>(new Set());
  const [gone, setGone] = useState<ReadonlySet<string>>(new Set()); // completed, until the data agrees
  const [failure, setFailure] = useState<string | null>(null);
  const move = useCallback((delta: number) => {
    setOffset((old) => Math.min(MAX_DAY_OFFSET, Math.max(0, old + delta)));
    setOpened(null);
    setFailure(null);
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "ArrowRight") move(1);
      else if (event.key === "ArrowLeft") move(-1);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [move]);

  // Forget a completed task once a refetch no longer lists it (a recurring one may come back).
  // Adjusting state while rendering, as React recommends, instead of in an effect.
  const [seenData, setSeenData] = useState(data);
  if (data !== seenData) {
    setSeenData(data);
    if (data) {
      const present = new Set(
        data.items.map((item) => `${item.kind}-${item.id}`),
      );
      const kept = [...gone].filter((key) => present.has(key));
      if (kept.length !== gone.size) setGone(new Set(kept));
    }
  }

  // Guest mode: remembered across day changes, so private cards do not flash back while a day loads.
  const [guest, setGuest] = useState<Guest | null>(null);
  const [seenGuest, setSeenGuest] = useState<Guest | undefined>(undefined);
  if (data?.guest !== seenGuest) {
    setSeenGuest(data?.guest);
    if (data?.guest) setGuest(data.guest);
  }
  const guestOn = guest?.active ?? false;
  const shown = (id: string) => !(guestOn && isPrivateCard(id));
  const toggleGuest = async (on: boolean) => {
    setGuest(await setGuestMode(on));
    setOpened(null);
    refetch();
  };

  const complete = (item: DayItem) => {
    const key = `${item.kind}-${item.id}`;
    setFailure(null);
    setLeaving((old) => new Set(old).add(key));
    completeTask(item.id).then(
      () => {
        setGone((old) => new Set(old).add(key));
        setLeaving((old) => without(old, key));
        refetch();
      },
      () => {
        setLeaving((old) => without(old, key));
        setFailure(`Could not complete “${item.title}”. Try again.`);
      },
    );
  };

  const swipe = useRef<{ x: number; y: number } | null>(null);
  // Until the hub has answered, show the viewer's own date rather than an empty column.
  // The sidebar is about now: only the list changes day, so another day keeps today's date.
  const date = formatDate(
    offset === 0 ? (data?.date ?? isoDate(now)) : isoDate(now),
  );
  const isToday = data?.date === isoDate(now);
  const items = data
    ? data.items.filter((item) => !gone.has(`${item.kind}-${item.id}`))
    : [];
  // Without any calendar or task data "nothing planned" would be a claim we cannot back up.
  const noFeed =
    data && !data.sources.gcal.available && !data.sources.todoist.available;

  const hasFilmNight =
    visibleFilmNightText(filmNight, now) !== null ||
    visibleStreamingText(streamingNow, now) !== null;
  const budgetNotes: BudgetNote[] = [
    { id: "price", present: !!(prices || fuel) },
    { id: "commute", present: !!commute && commute.directions.length > 0 },
    { id: "film-night", present: hasFilmNight },
    {
      id: "arr-shelf",
      present:
        offset === 0 && (!!arrShelfText(arrShelf) || !!arrDiskText(arrShelf)),
      urgent: !!arrDiskText(arrShelf),
    },
    { id: "shipped", present: offset === 0 && shippedDue(now) && hasShipped(shipped) },
    { id: "fresh-air", present: !!freshAir?.text },
    { id: "light", present: light?.status === "slot" },
    { id: "sun-patch", present: offset === 0 && !!sunPatch?.text },
    { id: "bridge-day", present: !!bridgeDays?.line },
    { id: "nature", present: !!nature?.note },
    { id: "novelty", present: !!novelty?.note },
    { id: "unusual", present: !!unusual },
    { id: "fjord", present: !!fjord?.unusual && fjord.status === "ok" && !!fjord.line },
    { id: "meter", present: offset === 0 && meterVisible(meter) },
    { id: "week-margin", present: offset === 0 && weekMarginDue(now) && hasWeekMargin(weekMargin) },
    { id: "sky", present: !!sky },
    { id: "library", present: !!library },
    { id: "garmin", present: !!garmin && shown("garmin") },
    {
      id: "birthday",
      present: !!birthdays && birthdays.length > 0 && shown("birthday"),
      urgent: !!birthdays?.some((b) => b.days_until <= 1),
    },
    {
      id: "horizon",
      present: offset === 0 && !!horizon && !horizon.calendar_stale,
    },
    {
      id: "reentry",
      present:
        offset === 0 &&
        shown("reentry") &&
        (reentry?.state === "before" || reentry?.state === "back"),
      urgent: true,
    },
    {
      id: "graveyard",
      present: offset === 0 && shown("graveyard") && !!graveyard && graveyard.tasks.length > 0,
    },
    {
      id: "almanac",
      present: offset === 0 && almanacCards(almanac).length > 0,
      urgent: almanacCards(almanac).some((i) => i.days_until <= ALMANAC_URGENT_DAYS),
    },
    { id: "facts", present: offset === 0 && shown("facts") && !!facts && facts.due_count > 0 },
    { id: "rhythms", present: offset === 0 && shown("rhythms") && !!rhythms && rhythms.length > 0 },
    { id: "circle", present: offset === 0 && shown("circle") && now.getDay() === 0 && !!circle },
  ];
  const budget = useNoteBudget(budgetNotes, engagement);

  return (
    <>
      {error && <HubBanner lastGoodAt={lastGoodAt} />}
      <TrackedCard id="health">
        <HealthNote health={serverHealth} />
      </TrackedCard>
      <div className="screen">
        <aside className="side" aria-label="Date and weather">
          <div className="when">
            <Clock now={now} />
            <div className="date">
              <span className="date-weekday">{date.weekdayShort}</span>{" "}
              <span>{date.day}</span>{" "}
              <span className="date-month">{date.month}</span>
            </div>
          </div>
          <div className="slot" data-slot="weather">
            {/* The sidebar always shows now: the list changes day (and is empty while a day loads), the sidebar does not. */}
            {(liveWeather || (data && isToday)) && (
              <TrackedCard id="weather">
                <WeatherNote
                  weather={liveWeather ?? data?.weather ?? null}
                  isToday
                  now={now}
                />
              </TrackedCard>
            )}
          </div>
          {offset === 0 && shown("pocket") && inPocketWindow(pocket, now) && (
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
          {commute &&
            commute.directions.length > 0 &&
            budget.show("commute") && (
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
          {offset === 0 && budget.show("arr-shelf") && (
            <div className="slot" data-slot="arr-shelf">
              <TrackedCard id="arr-shelf">
                <ArrShelfNote shelf={arrShelf} trim={shelfTrim} />
              </TrackedCard>
            </div>
          )}
          {offset === 0 && shippedDue(now) && hasShipped(shipped) && budget.show("shipped") && (
            <div className="slot" data-slot="shipped">
              <TrackedCard id="shipped">
                <ShippedCard shipped={shipped} now={now} onDismiss={dismissShipped} />
              </TrackedCard>
            </div>
          )}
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
          {offset === 0 && sunPatch?.text && budget.show("sun-patch") && (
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
          {offset === 0 && meterVisible(meter) && budget.show("meter") && (
            <div className="slot" data-slot="meter">
              <TrackedCard id="meter">
                <MeterNote meter={meter} />
              </TrackedCard>
            </div>
          )}
          {offset === 0 && edition && (
            <div className="slot" data-slot="edition">
              <TrackedCard id="edition">
                <EditionCard edition={edition} />
              </TrackedCard>
            </div>
          )}
          {offset === 0 && weekMarginDue(now) && hasWeekMargin(weekMargin) && budget.show("week-margin") && (
            <div className="slot" data-slot="week-margin">
              <TrackedCard id="week-margin">
                <WeekMarginCard margin={weekMargin} now={now} />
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
          <div className="slot" data-slot="library">
            {library && budget.show("library") && (
              <TrackedCard id="library">
                <LibraryNote library={library} now={now} />
              </TrackedCard>
            )}
          </div>
          <div className="slot" data-slot="garmin">
            {shown("garmin") && garmin && budget.show("garmin") && (
              <TrackedCard id="garmin">
                <GarminNote garmin={garmin} now={now} />
              </TrackedCard>
            )}
          </div>
          {shown("welfare") &&
            welfare &&
            welfare.enabled &&
            welfare.state === "nudge" &&
            isToday &&
            offset === 0 && (
              <div className="slot" data-slot="welfare">
                <TrackedCard id="welfare">
                  <WelfareNote welfare={welfare} confirm={sayImFine} />
                </TrackedCard>
              </div>
            )}
          {shown("checkin") && checkins && isToday && offset === 0 && (
            <div className="slot" data-slot="checkin">
              <TrackedCard id="checkin">
                <CheckinNote today={checkins.today} save={saveCheckin} />
              </TrackedCard>
            </div>
          )}
          {shown("wish") && wishes && isToday && offset === 0 && (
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
        </aside>
        <main
          className="timeline"
          aria-label="Timeline"
          onPointerDown={(event) => {
            swipe.current = { x: event.clientX, y: event.clientY };
          }}
          onPointerUp={(event) => {
            const start = swipe.current;
            swipe.current = null;
            if (!start) return;
            const dx = event.clientX - start.x;
            const dy = event.clientY - start.y;
            if (Math.abs(dx) >= 60 && Math.abs(dx) > 1.5 * Math.abs(dy))
              move(dx < 0 ? 1 : -1);
          }}
          onPointerCancel={() => {
            swipe.current = null;
          }}
        >
          {shown("search") && <SearchBox />}
          <div className="slot brief-slot" data-slot="brief">
            {offset === 0 && shown("brief") && (
              <TrackedCard id="brief">
                <BriefCard brief={brief} />
              </TrackedCard>
            )}
          </div>
          {offset === 0 && <AttentionLine items={attention} />}
          {offset === 0 && shown("tripwires") && (
            <TrackedCard id="tripwires">
              <TripwireNote tripwires={data?.tripwires} />
            </TrackedCard>
          )}
          {offset === 0 && budget.show("horizon") && (
            <TrackedCard id="horizon">
              <HorizonNote horizon={horizon} today={isoDate(now)} />
            </TrackedCard>
          )}
          <DayNav offset={offset} onChange={(next) => move(next - offset)} />
          <GuestChip active={guestOn} toggle={toggleGuest} />
          {failure && (
            <p className="failure" role="alert">
              {failure}
            </p>
          )}
          <div className="slot" data-slot="timeline">
            {guestOn && data && (
              <GuestFace plan={guestPlan(items)} />
            )}
            {!guestOn && data && (isToday || items.length > 0) && (
              <Timeline
                items={items}
                now={now}
                showNow={isToday}
                onOpen={setOpened}
                onComplete={complete}
                leaving={leaving}
                pencilled={(data.pencilled ?? []).filter(
                  (block) => !gone.has(`task-${block.task_id}`),
                )}
              />
            )}
            {!guestOn && data && items.length === 0 && !data.in_window && (
              <p className="empty">No data for this day</p>
            )}
            {!guestOn && data && items.length === 0 && data.in_window && !noFeed && (
              <p className="empty">Nothing planned</p>
            )}
          </div>
          {data && shown("tomorrow-preview") && <TomorrowPreview items={data.tomorrow_preview} />}
          {offset === 0 && shown("night-shift") && (
            <TrackedCard id="night-shift">
              <NightShiftCard data={nightShift} />
            </TrackedCard>
          )}
          {offset === 0 && shown("reentry") && budget.show("reentry") && (
            <TrackedCard id="reentry">
              <ReentryCard reentry={reentry} />
            </TrackedCard>
          )}
          {offset === 0 && shown("triage") && <TriageLink triage={triage} />}
          {offset === 0 && budget.show("almanac") && (
            <TrackedCard id="almanac">
              <AlmanacCard
                items={almanac}
                onDismiss={dismissAlmanac}
                onSnooze={(id, days) => snoozeAlmanac(id, addDays(isoDate(now), days))}
              />
            </TrackedCard>
          )}
          {offset === 0 && shown("facts") && budget.show("facts") && (
            <TrackedCard id="facts">
              <StillTrueCard facts={facts} onConfirm={(key) => confirmFact(key)} />
            </TrackedCard>
          )}
          {offset === 0 && shown("graveyard") && budget.show("graveyard") && (
            <TrackedCard id="graveyard">
              <GraveyardCard graveyard={graveyard} />
            </TrackedCard>
          )}
          {offset === 0 && (
            <TrackedCard id="quest">
              <QuestCard state={quest} />
            </TrackedCard>
          )}
          {offset === 0 && shown("worth-it") && (
            <TrackedCard id="worth-it">
              <WorthItCard card={worthIt} />
            </TrackedCard>
          )}
          {offset === 0 && shown("rhythms") && budget.show("rhythms") && (
            <TrackedCard id="rhythms">
              <RhythmNote rhythms={rhythms} now={now} />
            </TrackedCard>
          )}
          {offset === 0 && shown("circle") && budget.show("circle") && (
            <TrackedCard id="circle">
              <CircleNote line={circle} now={now} />
            </TrackedCard>
          )}
          <NoteBudget budget={budget} />
          <TopicLinks />
          {shown("sources") && <SourcesRow badges={badges} fresh={newSources} />}
          {shown("admin") && <AdminLink />}
          {data && (
            <TrackedCard id="source-notes">
              <SourceNotes sources={data.sources} now={now} />
            </TrackedCard>
          )}
        </main>
      </div>
      {opened && <ItemDetails item={opened} onClose={() => setOpened(null)} />}
    </>
  );
}

export default function App() {
  const route = useRoute();
  useAutoReload();
  useEscapeToDay(route.kind !== "day");
  return (
    <>
      <Screen route={route} />
      <PapercutButton screen={route.kind === "source" || route.kind === "topic" ? `${route.kind}-${route.id}` : route.kind} />
    </>
  );
}

function Screen({ route }: { route: Route }) {
  if (route.kind === "day") return <DayScreen />;
  if (route.kind === "admin") return <AdminPage />;
  if (route.kind === "backlog") return <BacklogPage />;
  if (route.kind === "access") return <AccessPage />;
  if (route.kind === "triage") return <TriagePage />;
  if (route.kind === "inbox") return <InboxPage />;
  if (route.kind === "edition") return <EditionPage />;
  if (route.kind === "away") return <NightShiftSettingsPage />;
  if (route.kind === "awayDetails") return <NightShiftDetailsPage />;
  if (route.kind === "topic") return <TopicRoute id={route.id} />;
  return <SourceRoute id={route.id} />;
}

/** A source page; opening it clears that source's "new" dot. */
function SourceRoute({ id }: { id: string }) {
  const page = getSourcePage(id);
  useEffect(() => {
    if (page) markSeen(id);
  }, [id, page]);
  if (!page) return <NotFoundPage />;
  return <page.Page />;
}
