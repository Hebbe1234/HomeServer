import type { SectionMeta } from "../types";

export const shippedCatalog: SectionMeta[] = [
  {
    id: "shipped-log",
    label: "Shipped log, all weeks",
    description: "Every finished week of what was built.",
    private: false,
    area: "shipped",
    load: () => import("./ShippedLogSection"),
  },
];
