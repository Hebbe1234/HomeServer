import type { SectionMeta } from "../types";

export const networkCatalog: SectionMeta[] = [
  {
    id: "network-line",
    label: "Internet line",
    description: "The week's verdict on the internet line and a 24 hour latency chart.",
    private: false,
    area: "network",
    load: () => import("./NetworkLineSection"),
  },
  {
    id: "network-online",
    label: "Devices online",
    description: "Devices seen on the home network right now; rename them or mark them known.",
    private: true,
    area: "network",
    load: () => import("./NetworkOnlineSection"),
  },
  {
    id: "network-offline",
    label: "Devices offline",
    description: "Devices that have been on the home network but are gone now.",
    private: true,
    area: "network",
    load: () => import("./NetworkOfflineSection"),
  },
];
