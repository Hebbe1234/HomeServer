import type { SectionMeta } from "../types";

export const notesCatalog: SectionMeta[] = [
  {
    id: "notes-list",
    label: "Notes",
    description: "Indexed notes with tag filters, and each note with its links and backlinks.",
    private: true,
    area: "notes",
    folds: false,
    load: () => import("./NotesSection"),
  },
];
