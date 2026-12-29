import type { SectionMeta } from "../types";

export const goalsCatalog: SectionMeta[] = [
  {
    id: "goals-list",
    label: "Goals",
    description: "Every goal with its progress against the pace it needs.",
    private: true,
    area: "goals",
    load: () => import("./GoalsSection"),
  },
];
