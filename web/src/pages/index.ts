import { DevPage } from "./DevPage";
import GoalsPage, { goalsBadgeCount } from "./GoalsPage";
import InstapaperPage, { instapaperBadgeCount } from "./InstapaperPage";
import { registerSourcePage } from "./registry";

/** Register every real source page; the badge shows only when the hub reports the source enabled. */
export function registerSourcePages(): void {
  registerSourcePage({ id: "github", label: "Dev", Page: DevPage, entry: "badge" });
  registerSourcePage({ id: "instapaper", label: "Instapaper", Page: InstapaperPage, count: instapaperBadgeCount });
  registerSourcePage({ id: "goals", label: "Goals", Page: GoalsPage, count: goalsBadgeCount });
}
