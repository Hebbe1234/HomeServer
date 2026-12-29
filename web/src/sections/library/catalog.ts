import type { SectionMeta } from "../types";

export const libraryCatalog: SectionMeta[] = [
  {
    id: "library-loans",
    label: "Library loans",
    description: "Every loan by due date, with renewal.",
    private: false,
    area: "library",
    folds: false,
    load: () => import("./LibraryLoansSection"),
  },
  {
    id: "library-reservations",
    label: "Library reservations",
    description: "Reserved books, ready for pickup or waiting.",
    private: false,
    area: "library",
    folds: false,
    load: () => import("./LibraryReservationsSection"),
  },
];
