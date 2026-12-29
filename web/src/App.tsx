import { lazy, Suspense, useCallback, useEffect, useState } from "react";

import { BreakingBanner } from "./components/BreakingBanner";
import { ChunkBoundary, ReloadNotice } from "./components/ChunkBoundary";
import { GuestChip } from "./components/GuestChip";
import { HealthNote } from "./components/HealthNote";
import { HubBanner } from "./components/HubBanner";
import { PapercutButton } from "./components/PapercutButton";
import { NotFoundPage } from "./components/SourcePage";
import { TrackedCard } from "./components/TrackedCard";
import { useAutoReload } from "./hooks/useAutoReload";
import { useAwayHeartbeat } from "./hooks/useAwayHeartbeat";
import { useBreakingNews } from "./hooks/useBreakingNews";
import { LayoutProvider, placementsIn, useLayoutContext } from "./hooks/useLayout";
import { useServerHealth } from "./hooks/useServerHealth";
import { useTriage } from "./hooks/useTriage";
import AdminRoute from "./sections/admin/AdminRoute";
import PersonPage from "./pages/PersonPage";
import { getSourcePage } from "./pages/registry";
import { ADMIN_HREF, TRIAGE_HREF, useEscapeToDay, topicHref, useRoute, type Route } from "./route";
import { Area } from "./sections/Area";
import { AwayDetailsRoom, AwaySettingsRoom } from "./sections/away/AwayRooms";
import { EngineRoom } from "./sections/engine/EngineRoom";
import { MealsRoom } from "./sections/meals/MealsRoom";
import { ShippedRoom } from "./sections/shipped/ShippedRoom";
import { AccessNotice } from "./sections/access/page";
import { BacklogLocked, BacklogMessages, QueueCount } from "./sections/backlog/page";
import { EditionNotice, InboxNotice, ParcelsNotice, TriageNotice } from "./sections/notices";
import { catalog } from "./sections/catalog";
import { LayoutPage, SingleSection } from "./sections/LayoutPage";
import MediaScreen from "./sections/media/MediaScreen";
import { PageData, useDay, useSectionGuest, useSectionNow, useTodayData } from "./sections/PageData";
import { frontCatalog } from "./sections/front/catalog";
import { BUILTIN_PAGES } from "./sections/pages";
import { LoadFailures } from "./sections/SectionHost";
import { markSeen } from "./sourceSeen";
import { readOpenedDay, rememberOpened, shouldAutoOpenTriage } from "./triageGate";

const ArrangePage = lazy(() => import("./pages/ArrangePage"));

const FRONT = ["front:side", "front:main"];

/** The front page's two columns are drawn from the arrangement; around them is what cannot be moved. */
function DayScreen() {
  const serverHealth = useServerHealth();
  const breaking = useBreakingNews();
  // The front sections come in one download: when it fails, say so once for all of them.
  const [unloaded, setUnloaded] = useState<ReadonlySet<string>>(new Set());
  const report = useCallback((id: string) => {
    if (!frontCatalog.some((m) => m.id === id)) return undefined;
    setUnloaded((old) => new Set(old).add(id));
    return () => setUnloaded((old) => new Set([...old].filter((other) => other !== id)));
  }, []);
  const broken = unloaded.size > 0;
  return (
    // /today is polled whatever is placed here: the hub banner depends on it.
    <PageData needsToday>
      <HubTrouble />
      <BreakingBanner items={breaking.items} onDismiss={breaking.dismiss} />
      <TrackedCard id="health">
        <HealthNote health={serverHealth} />
      </TrackedCard>
      <EveningTriage />
      <LoadFailures.Provider value={report}>
        <div className="screen">
          <aside className="side" aria-label="Date and weather">
            <Area area="front:side" />
          </aside>
          <main className="front-main" aria-label="Timeline">
            {broken && <ReloadNotice />}
            <Area area="front:main" />
            <WayToAdmin broken={broken} />
          </main>
        </div>
      </LoadFailures.Provider>
    </PageData>
  );
}

function HubTrouble() {
  const { error, lastGoodAt } = useTodayData();
  return error ? <HubBanner lastGoodAt={lastGoodAt} /> : null;
}

/** From the set evening time the triage opens by itself, once per day; back returns here. */
function EveningTriage() {
  const now = useSectionNow();
  const { offset } = useDay();
  const triage = useTriage();
  const { guestOn } = useSectionGuest(); // true also while the hub has not said
  const due =
    !guestOn &&
    offset === 0 && triage !== null && shouldAutoOpenTriage(now, triage.triggerTime, triage.tasks.length, readOpenedDay());
  useEffect(() => {
    if (!due) return;
    rememberOpened(new Date());
    window.location.hash = TRIAGE_HREF;
  }, [due]);
  return null;
}

/**
 * What keeps the owner from being locked out when sections were moved off the front page: a fixed
 * Admin link without the admin links (hidden from guests like them), and the guest chip without one
 * in either column, so guest mode can always be ended here.
 */
function WayToAdmin({ broken }: { broken: boolean }) {
  const { doc } = useLayoutContext();
  const { known, guestOn, toggle } = useSectionGuest();
  const onFront = (id: string) => FRONT.some((area) => placementsIn(doc, area).some((p) => p.section === id));
  // Sections that could not be loaded are as good as gone.
  const noLinks = broken || !onFront("admin-links");
  return (
    <>
      {noLinks && !guestOn && (
        <nav className="sources-row" aria-label="Admin">
          <ul className="sources-pills">
            <li>
              <a className="source-pill" href={ADMIN_HREF}>
                Admin
              </a>
            </li>
          </ul>
        </nav>
      )}
      {/* guestOn is also true while the hub has not said. */}
      {(broken || !onFront("guest-chip")) && (noLinks || guestOn) && <GuestChip active={known && guestOn} toggle={toggle} />}
    </>
  );
}

/** A route's name in a papercut; the hub takes 40 characters. */
function screenName(route: Route): string {
  const named = route.kind === "source" || route.kind === "topic" || route.kind === "section";
  return (named ? `${route.kind}-${route.id}` : route.kind).slice(0, 40);
}

export default function App() {
  const route = useRoute();
  useAutoReload();
  useAwayHeartbeat(); // every route counts as the browser being in use
  useEscapeToDay(route.kind !== "day");
  return (
    <LayoutProvider catalog={catalog}>
      <Screen route={route} />
      <PapercutButton screen={screenName(route)} />
    </LayoutProvider>
  );
}

function Screen({ route }: { route: Route }) {
  if (route.kind === "day") return <DayScreen />;
  if (route.kind === "admin") return <AdminRoute />;
  if (route.kind === "backlog") {
    return <LayoutPage id="backlog" notice={<BacklogMessages />} extra={<QueueCount />} locked={<BacklogLocked />} />;
  }
  if (route.kind === "access") return <LayoutPage id="access" notice={<AccessNotice />} />;
  if (route.kind === "triage") return <LayoutPage id="triage" notice={<TriageNotice />} />;
  if (route.kind === "inbox") return <LayoutPage id="inbox" notice={<InboxNotice />} />;
  if (route.kind === "edition") return <LayoutPage id="edition" notice={<EditionNotice />} />;
  if (route.kind === "meals") return <MealsRoom />;
  if (route.kind === "shipped") return <ShippedRoom />;
  if (route.kind === "engine") return <EngineRoom />;
  if (route.kind === "parcels") return <LayoutPage id="parcels" notice={<ParcelsNotice />} />;
  if (route.kind === "media") return <MediaScreen view={route.view} />;
  if (route.kind === "away") return <AwaySettingsRoom />;
  if (route.kind === "awayDetails") return <AwayDetailsRoom />;
  if (route.kind === "person") return <PersonPage name={route.name} />;
  if (route.kind === "topic") return <TopicRoute id={route.id} />;
  if (route.kind === "section") return <SingleSection id={route.id} />;
  if (route.kind === "arrange") return <ArrangeRoute />;
  return <SourceRoute id={route.id} />;
}

/** A topic or custom page. Built-in pages that cannot be arranged have no such address. */
function TopicRoute({ id }: { id: string }) {
  // A page with its own address needs what that address puts around the sections.
  if (BUILTIN_PAGES.some((p) => p.id === id && p.href !== topicHref(id))) return <NotFoundPage />;
  return <LayoutPage id={id} />;
}

function ArrangeRoute() {
  return (
    <ChunkBoundary>
      <Suspense fallback={<p className="empty">Loading…</p>}>
        <ArrangePage />
      </Suspense>
    </ChunkBoundary>
  );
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
