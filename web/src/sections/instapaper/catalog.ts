import type { SectionMeta } from "../types";

const instapaper = { private: true, area: "instapaper", folds: false } as const;

export const instapaperCatalog: SectionMeta[] = [
  {
    id: "instapaper-list",
    label: "Instapaper reading list",
    description: "Saved articles by folder, with sorting, a random pick and offline copies.",
    ...instapaper,
    load: () => import("./InstapaperListSection"),
  },
  {
    id: "instapaper-rescued",
    label: "Rescued articles",
    description: "Articles gone from Instapaper whose saved copy is kept.",
    ...instapaper,
    load: () => import("./InstapaperRescuedSection"),
  },
];
