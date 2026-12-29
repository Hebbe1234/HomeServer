import type { SectionMeta } from "../types";

export const booksCatalog: SectionMeta[] = [
  {
    id: "books-reading",
    label: "Books: reading now",
    description: "The books you are in the middle of.",
    private: true,
    area: "storygraph",
    load: () => import("./BooksReadingSection"),
  },
  {
    id: "books-finished",
    label: "Books: finished",
    description: "Books finished in the last year, with ratings.",
    private: true,
    area: "storygraph",
    load: () => import("./BooksFinishedSection"),
  },
];
