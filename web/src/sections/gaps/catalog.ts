import type { SectionMeta } from "../types";

export const gapsCatalog: SectionMeta[] = [
  {
    id: "gaps-grid",
    label: "Data completeness",
    description: "Whether each source's data was collected, one cell per day, with hours on tap.",
    private: false,
    area: "gaps",
    folds: false,
    load: () => import("./GapsGridSection"),
  },
];
