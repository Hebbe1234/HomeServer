import { createElement } from "react";

import { DevUnreachable } from "../sections/dev/DevUnreachable";
import { LibraryNotice } from "../sections/library/LibraryNotice";
import { YnabNotice } from "../sections/ynab/YnabNotice";
import { LayoutPage } from "../sections/LayoutPage";
import GapsPage from "./GapsPage";
import GoalsPage, { goalsBadgeCount } from "./GoalsPage";
import InstapaperPage, { instapaperBadgeCount } from "./InstapaperPage";
import NetworkPage from "./NetworkPage";
import NotesPage from "./NotesPage";
import { registerSourcePage } from "./registry";
import StandingOrdersPage from "./StandingOrdersPage";
import TripsPage from "./TripsPage";
import WeatherPage from "./WeatherPage";
import WhatsOnPage from "./WhatsOnPage";

/** The Dev page is nothing but sections. */
const DevPage = () => createElement(LayoutPage, { id: "github", notice: createElement(DevUnreachable) });

const LibraryPage = () => createElement(LayoutPage, { id: "library", notice: createElement(LibraryNotice) });
const YnabPage = () => createElement(LayoutPage, { id: "ynab", notice: createElement(YnabNotice) });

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
}
