import type { SectionMeta } from "../types";

const entry = (id: string, label: string, description: string, load: SectionMeta["load"]): SectionMeta => ({
  id,
  label,
  description,
  private: true,
  area: "admin",
  needsToken: true,
  load,
});

/** The same, for a panel whose hub routes do not ask for the admin token. */
const open = (id: string, label: string, description: string, load: SectionMeta["load"]): SectionMeta => ({
  id,
  label,
  description,
  private: true,
  area: "admin",
  load,
});

export const adminCatalog: SectionMeta[] = [
  entry("idea-review", "Ideas to review", "One idea at a time: approve, park or reject.", () => import("./IdeaReviewSection")),
  entry("idea-list", "All ideas", "Every open idea, with filters and bulk actions.", () => import("./IdeaListSection")),
  entry("idea-add", "Add idea", "Write a new idea.", () => import("./IdeaAddSection")),
  open("box-pet", "The box", "The box pet: its mood, meters and streak.", () => import("./BoxPetSection")),
  open("field-warnings", "Quiet failures", "Sources that run, but a field has gone mostly empty.", () => import("./FieldWarningsSection")),
  open("facts-ledger", "What the hub believes", "Every assumption, where it lives and when it was confirmed.", () => import("./FactsLedgerSection")),
  open("dead-series", "Series going quiet", "Recurring calendar series that are dying: keep, fortnightly or end.", () => import("./DeadSeriesSection")),
  open("dead-cards", "Cards nobody uses", "Cards seen often and never acted on, with retire and restore.", () => import("./DeadCardsSection")),
  open("wish-gaps", "Asked but missing", "What was asked of the hub in the last week that it could not give.", () => import("./WishGapsSection")),
  open("papercuts", "Papercuts", "Small annoyances logged on the spot, with where they happened.", () => import("./PapercutsSection")),
  entry("tap-tags", "Tap tags", "List, create and rotate NFC tags.", () => import("./TapTagsSection")),
  open("pruning-review", "Pruning review", "Keep, mute or retire each source and screen.", () => import("./PruningReviewSection")),
  entry("idea-autopsy", "Idea autopsy", "Did a shipped epic earn its place? Read-only.", () => import("./IdeaAutopsySection")),
  open("retyped", "Retyped", "Instructions you keep repeating.", () => import("./RetypedSection")),
  open("circle-people", "Circle settings", "Who is tracked: mute, aliases, target gap and extra people.", () => import("./CirclePeopleSection")),
  entry("unblock-desk", "Unblock desk", "The few things only you can do, best first.", () => import("./UnblockDeskSection")),
  open("ship-clock", "Ship clock", "When everything approved lands; amber above a week out.", () => import("./ShipClockSection")),
  entry("taste-ledger", "Taste ledger", "What has been learned about your taste.", () => import("./TasteLedgerSection")),
  {
    id: "admin-more",
    label: "More admin pages",
    description: "Data completeness, standing orders and the engine room.",
    private: true,
    area: "admin",
    load: () => import("./AdminMoreSection"),
  },
  entry("admin-token", "Undo and token", "Undo the last action, or forget the admin token.", () => import("./AdminTokenSection")),
];
