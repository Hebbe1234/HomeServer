import type { SectionMeta } from "../types";

export const whatsOnCatalog: SectionMeta[] = [
  {
    id: "whats-on",
    label: "What's on",
    description: "Films, concerts and other events in the next seven days, and later shows.",
    private: false,
    area: "whats_on",
    load: () => import("./WhatsOnSection"),
  },
];
