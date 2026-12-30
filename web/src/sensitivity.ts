import type { DayItem } from "./api/today";

/**
 * Which Day-screen cards are private: hidden (not rendered at all) while guest mode is on.
 * The one central list; the wiki page "Guest mode" mirrors it. A card id missing here is public.
 * Ids are section ids (also the TrackedCard ids). Every catalog section is listed, saying what its
 * catalog entry says (catalog.test.ts holds that).
 */
export const SENSITIVITY: Readonly<Record<string, "private" | "public">> = {
  // private: gift ideas, budget and runway, the cooling-off drawer, sleep and health, tasks
  birthday: "private", // shows "gift idea" hints
  budget: "private",
  runway: "private",
  wish: "private", // cooling-off drawer
  garmin: "private", // sleep
  checkin: "private", // mood and energy
  welfare: "private",
  brief: "private", // summarises tasks, sleep and money
  tripwires: "private", // price and budget alerts
  graveyard: "private", // tasks
  facts: "private", // home and work assumptions
  triage: "private", // tasks
  rhythms: "private", // habits and tasks
  circle: "private", // people
  reentry: "private", // trips and absences
  "night-shift": "private",
  search: "private", // search reaches everything
  admin: "private",
  sources: "private",
  "worth-it": "private", // purchases and amounts
  pocket: "private", // errand tasks and gift ideas
  detour: "private", // errand task titles
  "fresh-start": "private", // names of lapsed goals and rhythms
  "tomorrow-preview": "private", // may list tasks
  parcels: "private", // what you ordered
  trip: "private", // where you are going and when
  "admin-links": "private",
  "dark-launches": "private",
  "wish-add": "private",
  "storygraph-shelf": "private", // titles of borrowed books (an attention line)
  // public: everything else on the screen
  weather: "public",
  price: "public",
  commute: "public",
  "film-night": "public",
  sealed: "public", // a masked label; the card itself hides the event from guests
  "arr-shelf": "public",
  "fresh-air": "public",
  light: "public",
  "bridge-day": "public",
  nature: "public",
  novelty: "public",
  unusual: "public",
  fjord: "public",
  edition: "public",
  meals: "public", // tonight's dinner
  "week-margin": "public",
  sky: "public",
  library: "public",
  horizon: "public",
  health: "public",
  almanac: "public", // tax and admin deadlines
  "source-notes": "public",
  clock: "public",
  "standing-orders": "public",
  attention: "public",
  "guest-chip": "public",
  timeline: "public",
  "page-buttons": "public",
  stockpile: "public",
  shipped: "public",
  "home-more": "public",
  meter: "public",
  "inbox-queue": "private",
  "backlog-add": "private",
  "backlog-queue": "private",
  "access-sessions": "private",
  "access-feed": "private",
  "access-tokens": "private",
  "access-exposure": "private",
  "parcels-list": "private",
  "parcels-add": "private",
  "ynab-left": "private",
  "ynab-wishes": "private",
  "ynab-notes": "private",
  "ynab-groups": "private",
  "ynab-accounts": "private",
  "ynab-upcoming": "private",
  "ynab-subscriptions": "private",
  "library-loans": "public",
  "library-reservations": "public",
  "whats-on": "public",
  "forecast-skill": "public",
  "goals-list": "private",
  "instapaper-list": "private",
  "instapaper-rescued": "private",
  "notes-list": "private",
  "gaps-grid": "public",
  promises: "private", // purchases with prices, tripwire texts, overdue habits
  "books-reading": "private",
  "books-finished": "private",
  "edition-stories": "public",
  "triage-moot": "private",
  "triage-stack": "private",
  "person-birthday": "private",
  "person-gifts": "private",
  "person-meetings": "private",
  "person-events": "private",
  "dev-counts": "public",
  "dev-history": "public",
  "claude-usage": "public",
  "agent-yield": "public",
  "trips-head": "private",
  "trips-bookings": "private",
  "trips-weather": "private",
  "trips-packing": "private",
  "trips-others": "private",
  "trips-new": "private",
  "network-line": "public",
  "network-online": "private",
  "network-offline": "private",
  "engine-feed": "private",
  "engine-lamps": "private",
  "engine-vitals": "private",
  "meals-week": "public",
  "meals-grocery": "public",
  "shipped-log": "public",
  "away-shipped": "private",
  "away-records": "private",
  "away-hiccups": "private",
  "away-settings": "private",
  "media-finder": "public",
  "media-hero": "public",
  "media-local-movies": "public",
  "media-local-series": "public",
  "media-series-lists": "private",
  "media-streaming": "private",
  "media-watchlist": "private",
  "media-year": "private",
  "media-watched": "private",
  "media-contrarian": "private",
  "media-leaving": "private",
  "media-storage-view": "public",
  "idea-review": "private",
  "idea-list": "private",
  "idea-add": "private",
  "field-warnings": "private",
  "dead-series": "private",
  "dead-cards": "private",
  "wish-gaps": "private",
  papercuts: "private",
  "idea-autopsy": "private",
  "ship-clock": "private",
  "box-pet": "private",
  "facts-ledger": "private",
  "tap-tags": "private",
  "pruning-review": "private",
  retyped: "private",
  "circle-people": "private",
  "unblock-desk": "private",
  "taste-ledger": "private",
  "admin-more": "private",
  "admin-token": "private",
};

/** Items (calendar events or tasks) whose title carries this word are private as well. */
export const PRIVATE_WORD = "privat";

export function isPrivateCard(id: string): boolean {
  return SENSITIVITY[id] === "private";
}

export function isPrivateItem(item: Pick<DayItem, "title">): boolean {
  return item.title.toLowerCase().includes(PRIVATE_WORD);
}

/** What the guest face lists: the calendar events still ahead today, no tasks, nothing private. */
export function guestPlan(items: readonly DayItem[]): DayItem[] {
  return items.filter(
    (item) =>
      item.kind === "event" && item.state !== "ended" && item.group !== "overdue" && !isPrivateItem(item),
  );
}
