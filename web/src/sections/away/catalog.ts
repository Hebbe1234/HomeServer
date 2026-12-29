import type { SectionMeta } from "../types";

export const awayCatalog: SectionMeta[] = [
  {
    id: "away-shipped",
    label: "Away: shipped work",
    description: "Merged PRs and closed issues since you last looked.",
    private: true,
    area: "away-details",
    load: () => import("./AwayShippedSection"),
  },
  {
    id: "away-records",
    label: "Away: new records",
    description: "What the sources brought in since you last looked.",
    private: true,
    area: "away-details",
    load: () => import("./AwayRecordsSection"),
  },
  {
    id: "away-hiccups",
    label: "Away: hiccups",
    description: "Sources that failed or went quiet since you last looked.",
    private: true,
    area: "away-details",
    load: () => import("./AwayHiccupsSection"),
  },
  {
    id: "away-settings",
    label: "Away: what to show",
    description: "Which groups While you were away may tell you.",
    private: true,
    area: "away",
    load: () => import("./AwaySettingsSection"),
  },
];
