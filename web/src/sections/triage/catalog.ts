import type { SectionMeta } from "../types";

export const triageCatalog: SectionMeta[] = [
  {
    id: "triage-moot",
    label: "Already done?",
    description: "A task the world seems to have finished already: close it or keep it.",
    private: true,
    area: "triage",
    load: () => import("./TriageMootSection"),
  },
  {
    id: "triage-stack",
    label: "Triage cards",
    description: "Overdue tasks one at a time, each given a new day.",
    private: true,
    area: "triage",
    load: () => import("./TriageStackSection"),
  },
];
