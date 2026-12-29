import {
  ACCESS_HREF,
  ADMIN_HREF,
  AWAY_DETAILS_HREF,
  AWAY_HREF,
  BACKLOG_HREF,
  EDITION_HREF,
  ENGINE_HREF,
  INBOX_HREF,
  MEALS_HREF,
  MEDIA_HREF,
  MEDIA_STORAGE_HREF,
  SHIPPED_HREF,
  sourceHref,
  topicHref,
  TRIAGE_HREF,
} from "../route";

export interface BuiltinPage {
  id: string;
  label: string;
  href: string;
  /** Whether the front page links to it by default. */
  button: boolean;
}

const topic = (id: string, label: string): BuiltinPage => ({ id, label, href: topicHref(id), button: true });
const fixed = (id: string, label: string, href: string): BuiltinPage => ({ id, label, href, button: false });
const source = (id: string, label: string): BuiltinPage => fixed(id, label, sourceHref(id));

/** Every page with a fixed address, except the front page. */
export const BUILTIN_PAGES: BuiltinPage[] = [
  topic("home", "Today & home"),
  topic("outdoors", "Outdoors"),
  topic("me", "Me"),
  topic("upkeep", "Housekeeping"),
  { ...fixed("media", "Media", MEDIA_HREF), button: true },
  source("github", "Dev"),
  fixed("media-storage", "Media storage", MEDIA_STORAGE_HREF),
  fixed("admin", "Admin", ADMIN_HREF),
  fixed("backlog", "Backlog", BACKLOG_HREF),
  fixed("access", "Access", ACCESS_HREF),
  fixed("triage", "Triage", TRIAGE_HREF),
  fixed("inbox", "Inbox", INBOX_HREF),
  fixed("away", "Night shift", AWAY_HREF),
  fixed("away-details", "While you were away", AWAY_DETAILS_HREF),
  fixed("edition", "Edition", EDITION_HREF),
  fixed("meals", "Meals", MEALS_HREF),
  fixed("shipped", "Shipped", SHIPPED_HREF),
  fixed("engine", "Engine room", ENGINE_HREF),
  fixed("parcels", "Parcels", "#/parcels"),
  source("instapaper", "Instapaper"),
  source("ynab", "YNAB"),
  source("network", "Network"),
  source("weather", "Weather"),
  source("whats_on", "What's on"),
  source("goals", "Goals"),
  source("trips", "Trips"),
  source("notes", "Notes"),
  source("gaps", "Data completeness"),
  source("standing-orders", "Standing orders"),
  source("library", "Library"),
  source("storygraph", "Books"),
  // The Person page has no address of its own: #/p/<name>.
  fixed("person", "Person", "#/"),
];

export function pageHref(id: string): string {
  return BUILTIN_PAGES.find((p) => p.id === id)?.href ?? topicHref(id);
}

/** False for a page with no address of its own (Person): a button for it could only lead home. */
export function canHaveButton(id: string): boolean {
  return pageHref(id) !== "#/";
}
