import { createElement } from "react";

import { DevUnreachable } from "../sections/dev/DevUnreachable";
import { BooksNotice } from "../sections/books/BooksNotice";
import { goalsBadgeCount } from "../sections/goals/badge";
import { GapsNotice } from "../sections/gaps/GapsNotice";
import { InstapaperNotice } from "../sections/instapaper/InstapaperNotice";
import { instapaperBadgeCount } from "../sections/instapaper/useReadingList";
import { NotesNotice } from "../sections/notes/NotesNotice";
import { LibraryNotice } from "../sections/library/LibraryNotice";
import { OrdersNotice } from "../sections/orders/OrdersNotice";
import { YnabNotice } from "../sections/ynab/YnabNotice";
import { LayoutPage } from "../sections/LayoutPage";
import { registerSourcePage } from "./registry";

/** The Dev page is nothing but sections. */
const DevPage = () => createElement(LayoutPage, { id: "github", notice: createElement(DevUnreachable) });

const LibraryPage = () => createElement(LayoutPage, { id: "library", notice: createElement(LibraryNotice) });
const InstapaperPage = () => createElement(LayoutPage, { id: "instapaper", notice: createElement(InstapaperNotice) });
const NotesPage = () => createElement(LayoutPage, { id: "notes", notice: createElement(NotesNotice) });
const GapsPage = () => createElement(LayoutPage, { id: "gaps", notice: createElement(GapsNotice) });
const YnabPage = () => createElement(LayoutPage, { id: "ynab", notice: createElement(YnabNotice) });
/** Pages that are nothing but sections. */
const WeatherPage = () => createElement(LayoutPage, { id: "weather" });
const WhatsOnPage = () => createElement(LayoutPage, { id: "whats_on" });
const GoalsPage = () => createElement(LayoutPage, { id: "goals" });
const NetworkPage = () => createElement(LayoutPage, { id: "network" });
const TripsPage = () => createElement(LayoutPage, { id: "trips" });

const StandingOrdersPage = () => createElement(LayoutPage, { id: "standing-orders", notice: createElement(OrdersNotice) });
const BooksPage = () => createElement(LayoutPage, { id: "storygraph", notice: createElement(BooksNotice) });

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
