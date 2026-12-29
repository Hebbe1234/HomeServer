import type { SectionMeta } from "../types";

export const ordersCatalog: SectionMeta[] = [
  {
    id: "promises",
    label: "Promises",
    description: "Everything the hub has promised, with the next time it can fire and tonight's verdict.",
    private: false,
    area: "standing-orders",
    load: () => import("./OrdersListSection"),
  },
];
