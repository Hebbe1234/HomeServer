import { useCallback, useEffect, useRef, useState } from "react";

import { completeTask } from "./api/complete";
import { setGuestMode, type Guest } from "./api/guestMode";
import type { DayItem } from "./api/today";
import { GuestChip } from "./components/GuestChip";
import { GuestFace } from "./components/GuestFace";
import { guestPlan, isPrivateCard } from "./sensitivity";
import { AttentionLine } from "./components/AttentionLine";
import { saveCheckin } from "./api/checkin";
import { BriefCard } from "./components/BriefCard";
import { CheckinNote } from "./components/CheckinNote";
import { Clock } from "./components/Clock";
import { DayNav, MAX_DAY_OFFSET } from "./components/DayNav";
import { HealthNote } from "./components/HealthNote";
import { BreakingBanner } from "./components/BreakingBanner";
import { HubBanner } from "./components/HubBanner";
import { SearchBox } from "./components/SearchBox";
import { LibraryNote } from "./components/LibraryNote";
import { ParcelCard } from "./components/ParcelCard";
import { FreshStartCard } from "./components/FreshStartCard";
import { PriceCard } from "./components/PriceCard";
import { ItemDetails } from "./components/ItemDetails";
import { SourceNotes } from "./components/SourceNotes";
import { SourcesRow } from "./components/SourcesRow";
import { TopicLinks } from "./components/TopicLinks";
import { WishAdd } from "./components/WishAdd";
import { addWish } from "./api/coolingOff";
import { TopicRoute } from "./pages/TopicRoute";
import { Timeline } from "./components/Timeline";
import { TomorrowPreview } from "./components/TomorrowPreview";
import { TrackedCard } from "./components/TrackedCard";
import { StandingOrdersNote } from "./components/StandingOrdersNote";
import { WeatherNote } from "./components/WeatherNote";
import { addDays, formatDate, isoDate } from "./format";
import { useAutoReload } from "./hooks/useAutoReload";
import { useAwayHeartbeat } from "./hooks/useAwayHeartbeat";
import AccessPage from "./pages/AccessPage";
import NightShiftDetailsPage from "./pages/NightShiftDetailsPage";
import NightShiftSettingsPage from "./pages/NightShiftSettingsPage";
import EnginePage from "./pages/EnginePage";
import ParcelsPage from "./pages/ParcelsPage";
import ShippedPage from "./pages/ShippedPage";
import AdminPage from "./pages/AdminPage";
import BacklogPage from "./pages/BacklogPage";
import InboxPage from "./pages/InboxPage";
import EditionPage from "./pages/EditionPage";
import PersonPage from "./pages/PersonPage";
import MealsPage from "./pages/MealsPage";
import MediaPage from "./pages/MediaPage";
import TriagePage from "./pages/TriagePage";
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
import { useAttention } from "./hooks/useAttention";
import { useCheckins } from "./hooks/useCheckins";
import { useFreshStart } from "./hooks/useFreshStart";
import { useFuel } from "./hooks/useFuel";
import { useLibrary } from "./hooks/useLibrary";
import { useParcels } from "./hooks/useParcels";
import { useBreakingNews } from "./hooks/useBreakingNews";
import { usePrices } from "./hooks/usePrices";
import { useBrief } from "./hooks/useBrief";
import { useEdition } from "./hooks/useEdition";
import { useSourceBadges } from "./hooks/useSourceBadges";
import { useStandingOrders } from "./hooks/useStandingOrders";
import { useServerHealth } from "./hooks/useServerHealth";
import { useNewSources } from "./hooks/useNewSources";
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
  const serverHealth = useServerHealth();
  const standingOrders = useStandingOrders();
  const brief = useBrief();
  const { edition } = useEdition();
  const library = useLibrary();
  const parcels = useParcels();
  const checkins = useCheckins();
  const prices = usePrices();
  const freshStart = useFreshStart();
  const breaking = useBreakingNews();
  const fuel = useFuel();
  const { items: attention, refetch: refetchAttention } = useAttention();
  const triage = useTriage();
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
  // The attention line is polled slowly, so guest mode filters it here instead of waiting for a poll.
  const attentionShown = attention && attention.filter((item) => shown(item.id));
  const toggleGuest = async (on: boolean) => {
    setGuest(await setGuestMode(on));
    setOpened(null);
    refetch();
    refetchAttention();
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

  return (
    <>
      {error && <HubBanner lastGoodAt={lastGoodAt} />}
      <BreakingBanner items={breaking.items} onDismiss={breaking.dismiss} />
      <TrackedCard id="health">
        <HealthNote health={serverHealth} />
      </TrackedCard>
      <StandingOrdersNote orders={standingOrders} />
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
          {(prices || fuel) && (
            <div className="slot" data-slot="prices">
              <TrackedCard id="price">
                <PriceCard prices={prices} fuel={fuel} now={now} />
              </TrackedCard>
            </div>
          )}
          {library && (
            <div className="slot" data-slot="library">
              <TrackedCard id="library">
                <LibraryNote library={library} now={now} />
              </TrackedCard>
            </div>
          )}
          {shown("parcels") && parcels && parcels.some((p) => !p.archived && p.status !== "delivered") && (
            <div className="slot" data-slot="parcels">
              <TrackedCard id="parcels">
                <ParcelCard parcels={parcels} now={now} />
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
          {offset === 0 && <AttentionLine items={attentionShown} />}
          {offset === 0 && shown("fresh-start") && freshStart.offer !== null && (
            <div className="slot" data-slot="fresh-start">
              <TrackedCard id="fresh-start">
                <FreshStartCard offer={freshStart.offer} onAct={freshStart.act} />
              </TrackedCard>
            </div>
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
          <TopicLinks />
          {shown("sources") && <SourcesRow badges={badges} fresh={newSources} newsCount={edition?.stories.length ?? null} />}
          {shown("admin") ? (
            <AdminLink>{shown("wish") && <WishAdd add={addWish} onAdded={nothingToReload} />}</AdminLink>
          ) : (
            shown("wish") && (
              <section className="wish" aria-label="Add a wish">
                <WishAdd add={addWish} onAdded={nothingToReload} />
              </section>
            )
          )}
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

/** The front page only adds wishes; the lists that show them load on their own pages. */
const nothingToReload = () => {};

export default function App() {
  const route = useRoute();
  useAutoReload();
  useAwayHeartbeat(); // every route counts as the browser being in use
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
  if (route.kind === "meals") return <MealsPage />;
  if (route.kind === "shipped") return <ShippedPage />;
  if (route.kind === "engine") return <EnginePage />;
  if (route.kind === "parcels") return <ParcelsPage />;
  if (route.kind === "media") return <MediaPage view={route.view} />;
  if (route.kind === "away") return <NightShiftSettingsPage />;
  if (route.kind === "awayDetails") return <NightShiftDetailsPage />;
  if (route.kind === "person") return <PersonPage name={route.name} />;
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
