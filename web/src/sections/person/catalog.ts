import type { SectionMeta } from "../types";

/** Sections about one person: they ask which one when placed outside the Person page. */
export const personCatalog: SectionMeta[] = [
  {
    id: "person-birthday",
    label: "Person: birthday",
    description: "A person's next birthday, age and notes. Asks which person away from their page.",
    private: true,
    area: "person",
    load: () => import("./PersonBirthdaySection"),
  },
  {
    id: "person-gifts",
    label: "Person: gift ideas",
    description: "Gift ideas kept for one person. Asks which person away from their page.",
    private: true,
    area: "person",
    load: () => import("./PersonGiftsSection"),
  },
  {
    id: "person-meetings",
    label: "Person: meetings",
    description: "When you last met one person and how often. Asks which person away from their page.",
    private: true,
    area: "person",
    load: () => import("./PersonMeetingsSection"),
  },
  {
    id: "person-events",
    label: "Person: recent events",
    description: "Recent calendar events with one person. Asks which person away from their page.",
    private: true,
    area: "person",
    load: () => import("./PersonEventsSection"),
  },
];
