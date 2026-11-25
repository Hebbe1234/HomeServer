import { DevPage } from "./DevPage";
import { registerSourcePage } from "./registry";

/** Register every real source page; the badge shows only when the hub reports the source enabled. */
export function registerSourcePages(): void {
  registerSourcePage({ id: "github", label: "Dev", Page: DevPage, entry: "badge" });
}
