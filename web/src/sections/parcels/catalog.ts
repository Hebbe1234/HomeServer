import type { SectionMeta } from "../types";

export const parcelsCatalog: SectionMeta[] = [
  {
    id: "parcels-list",
    label: "Parcels list",
    description: "Every parcel on its way, and the delivered ones folded away.",
    private: true,
    area: "parcels",
    load: () => import("./ParcelsListSection"),
  },
  {
    id: "parcels-add",
    label: "Follow a parcel",
    description: "Add a tracking number to follow.",
    private: true,
    area: "parcels",
    openLink: false,
    load: () => import("./ParcelsAddSection"),
  },
];
