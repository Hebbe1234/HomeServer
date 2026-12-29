import type { SectionMeta } from "../types";

export const engineCatalog: SectionMeta[] = [
  {
    id: "engine-feed",
    label: "Engine feed",
    description: "What the hub did lately, live.",
    private: true,
    area: "engine",
    load: () => import("./EngineFeedSection"),
  },
  {
    id: "engine-lamps",
    label: "Source lamps",
    description: "One lamp for every source.",
    private: true,
    area: "engine",
    load: () => import("./EngineLampsSection"),
  },
  {
    id: "engine-vitals",
    label: "Box vitals",
    description: "Disk, memory, load and the next run.",
    private: true,
    area: "engine",
    load: () => import("./EngineVitalsSection"),
  },
];
