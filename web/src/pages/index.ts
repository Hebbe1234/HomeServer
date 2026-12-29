import { createElement, type ComponentType } from "react";

import { goalsBadgeCount } from "../sections/goals/badge";
import { instapaperBadgeCount } from "../sections/instapaper/useReadingList";
import { LayoutPage } from "../sections/LayoutPage";
import {
  BooksNotice,
  DevNotice,
  GapsNotice,
  GoalsNotice,
  InstapaperNotice,
  LibraryNotice,
  NetworkNotice,
  NotesNotice,
  OrdersNotice,
  TripsNotice,
  WeatherNotice,
  WhatsOnNotice,
  YnabNotice,
} from "../sections/notices";
import { registerSourcePage } from "./registry";

/** A page that is nothing but sections, with its word for when they have nothing to draw. */
const page = (id: string, Notice: ComponentType) => () => createElement(LayoutPage, { id, notice: createElement(Notice) });

const DevPage = page("github", DevNotice);
const LibraryPage = page("library", LibraryNotice);
const InstapaperPage = page("instapaper", InstapaperNotice);
const NotesPage = page("notes", NotesNotice);
const GapsPage = page("gaps", GapsNotice);
const YnabPage = page("ynab", YnabNotice);
const WeatherPage = page("weather", WeatherNotice);
const WhatsOnPage = page("whats_on", WhatsOnNotice);
const GoalsPage = page("goals", GoalsNotice);
const NetworkPage = page("network", NetworkNotice);
const TripsPage = page("trips", TripsNotice);
const StandingOrdersPage = page("standing-orders", OrdersNotice);
const BooksPage = page("storygraph", BooksNotice);

/** Register every real source page; the badge shows only when the hub reports the source enabled. */
export function registerSourcePages(): void {
  registerSourcePage({ id: "library", label: "Library", Page: LibraryPage, entry: "card" });
  registerSourcePage({ id: "github", label: "Dev", Page: DevPage, entry: "badge" });
  registerSourcePage({ id: "instapaper", label: "Instapaper", Page: InstapaperPage, count: instapaperBadgeCount });
  registerSourcePage({ id: "ynab", label: "YNAB", Page: YnabPage });
  registerSourcePage({ id: "network", label: "Network", Page: NetworkPage });
  registerSourcePage({ id: "weather", label: "Weather", Page: WeatherPage });
  registerSourcePage({ id: "whats_on", label: "What's on", Page: WhatsOnPage });
  registerSourcePage({ id: "goals", label: "Goals", Page: GoalsPage, count: goalsBadgeCount });
  registerSourcePage({ id: "trips", label: "Trips", Page: TripsPage });
  registerSourcePage({ id: "notes", label: "Notes", Page: NotesPage });
  registerSourcePage({ id: "gaps", label: "Data completeness", Page: GapsPage });
  registerSourcePage({ id: "standing-orders", label: "Standing orders", Page: StandingOrdersPage });
  registerSourcePage({ id: "storygraph", label: "Books", Page: BooksPage });
}
