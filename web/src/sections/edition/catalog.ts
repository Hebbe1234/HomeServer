import type { SectionMeta } from "../types";

export const editionCatalog: SectionMeta[] = [
  {
    id: "edition-stories",
    label: "The Edition",
    description: "Today's short, finite list of stories, ending with the closing line.",
    private: false,
    area: "edition",
    load: () => import("./EditionStoriesSection"),
  },
];
