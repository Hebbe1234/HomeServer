import { lazy, Suspense, useEffect } from "react";

import { BreakingBanner } from "./components/BreakingBanner";
import { ChunkBoundary } from "./components/ChunkBoundary";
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
import { getSourcePage } from "./pages/registry";
import { ADMIN_HREF, TRIAGE_HREF, useEscapeToDay, useRoute, type Route } from "./route";
import { Area } from "./sections/Area";
import { catalog } from "./sections/catalog";
import { LayoutPage, SingleSection } from "./sections/LayoutPage";
import { PageData, useDay, useSectionGuest, useSectionNow, useTodayData } from "./sections/PageData";
import { BUILTIN_PAGES } from "./sections/pages";
import { markSeen } from "./sourceSeen";
import { readOpenedDay, rememberOpened, shouldAutoOpenTriage } from "./triageGate";

const ArrangePage = lazy(() => import("./pages/ArrangePage"));

const FRONT = ["front:side", "front:main"];

/** The front page's two columns are drawn from the arrangement; around them is what cannot be moved. */
function DayScreen() {
  const serverHealth = useServerHealth();
  const breaking = useBreakingNews();
  return (
    // /today is polled whatever is placed here: the hub banner depends on it.
    <PageData needsToday>
      <HubTrouble />
      <BreakingBanner items={breaking.items} onDismiss={breaking.dismiss} />
      <TrackedCard id="health">
        <HealthNote health={serverHealth} />
      </TrackedCard>
      <EveningTriage />
      <div className="screen">
        <aside className="side" aria-label="Date and weather">
          <Area area="front:side" />
        </aside>
        <main className="front-main" aria-label="Timeline">
          <Area area="front:main" />
          <WayToAdmin />
        </main>
      </div>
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
  const due =
    offset === 0 && triage !== null && shouldAutoOpenTriage(now, triage.triggerTime, triage.tasks.length, readOpenedDay());
  useEffect(() => {
    if (!due) return;
    rememberOpened(new Date());
    window.location.hash = TRIAGE_HREF;
  }, [due]);
  return null;
}

/**
 * A fixed Admin link for when the admin links were moved off the front page. It is hidden from guests
 * like them, so without a guest chip in either column the chip comes too: guest mode can be ended here.
 */
function WayToAdmin() {
  const { doc } = useLayoutContext();
  const { known, guestOn, toggle } = useSectionGuest();
  const onFront = (id: string) => FRONT.some((area) => placementsIn(doc, area).some((p) => p.section === id));
  if (onFront("admin-links")) return null;
  return (
    <>
      {!guestOn && (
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
      {!onFront("guest-chip") && <GuestChip active={known && guestOn} toggle={toggle} />}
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
  if (route.kind === "section") return <SingleSection id={route.id} />;
  if (route.kind === "arrange") return <ArrangeRoute />;
  return <SourceRoute id={route.id} />;
}

/** A topic or custom page. Built-in pages that cannot be arranged have no such address. */
function TopicRoute({ id }: { id: string }) {
  if (BUILTIN_PAGES.some((p) => p.id === id && !p.movable)) return <NotFoundPage />;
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
