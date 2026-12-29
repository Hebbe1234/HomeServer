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
  /** Whether sections can be arranged on it. */
  movable: boolean;
}

const topic = (id: string, label: string): BuiltinPage => ({ id, label, href: topicHref(id), button: true, movable: true });
const fixed = (id: string, label: string, href: string): BuiltinPage => ({ id, label, href, button: false, movable: false });
const source = (id: string, label: string): BuiltinPage => fixed(id, label, sourceHref(id));

/** Every page with a fixed address, except the front page. */
export const BUILTIN_PAGES: BuiltinPage[] = [
  topic("home", "Today & home"),
  topic("outdoors", "Outdoors"),
  topic("me", "Me"),
  topic("upkeep", "Housekeeping"),
  { ...fixed("media", "Media", MEDIA_HREF), button: true, movable: true },
  { ...source("github", "Dev"), movable: true },
  { ...fixed("media-storage", "Media storage", MEDIA_STORAGE_HREF), movable: true },
  { ...fixed("admin", "Admin", ADMIN_HREF), movable: true },
  { ...fixed("backlog", "Backlog", BACKLOG_HREF), movable: true },
  { ...fixed("access", "Access", ACCESS_HREF), movable: true },
  { ...fixed("triage", "Triage", TRIAGE_HREF), movable: true },
  { ...fixed("inbox", "Inbox", INBOX_HREF), movable: true },
  { ...fixed("away", "Night shift", AWAY_HREF), movable: true },
  { ...fixed("away-details", "While you were away", AWAY_DETAILS_HREF), movable: true },
  { ...fixed("edition", "Edition", EDITION_HREF), movable: true },
  { ...fixed("meals", "Meals", MEALS_HREF), movable: true },
  { ...fixed("shipped", "Shipped", SHIPPED_HREF), movable: true },
  { ...fixed("engine", "Engine room", ENGINE_HREF), movable: true },
  { ...fixed("parcels", "Parcels", "#/parcels"), movable: true },
  { ...source("instapaper", "Instapaper"), movable: true },
  { ...source("ynab", "YNAB"), movable: true },
  { ...source("network", "Network"), movable: true },
  { ...source("weather", "Weather"), movable: true },
  { ...source("whats_on", "What's on"), movable: true },
  { ...source("goals", "Goals"), movable: true },
  { ...source("trips", "Trips"), movable: true },
  { ...source("notes", "Notes"), movable: true },
  { ...source("gaps", "Data completeness"), movable: true },
  { ...source("standing-orders", "Standing orders"), movable: true },
  { ...source("library", "Library"), movable: true },
  { ...source("storygraph", "Books"), movable: true },
  // The Person page has no address of its own: #/p/<name>.
  { ...fixed("person", "Person", "#/"), movable: true },
];

export function pageHref(id: string): string {
  return BUILTIN_PAGES.find((p) => p.id === id)?.href ?? topicHref(id);
}

/** False for a page with no address of its own (Person): a button for it could only lead home. */
export function canHaveButton(id: string): boolean {
  return pageHref(id) !== "#/";
}
