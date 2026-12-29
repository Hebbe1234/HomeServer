import type { SectionMeta } from "../types";

export const accessCatalog: SectionMeta[] = [
  {
    id: "access-sessions",
    label: "Browser sessions",
    description: "Where the owner is signed in, with revoke.",
    private: true,
    area: "access",
    load: () => import("./AccessSessionsSection"),
  },
  {
    id: "access-feed",
    label: "Calendar feed",
    description: "The calendar feed link: make, rotate or revoke.",
    private: true,
    area: "access",
    load: () => import("./AccessFeedSection"),
  },
  {
    id: "access-tokens",
    label: "Machine tokens",
    description: "Tokens that programs use, with revoke.",
    private: true,
    area: "access",
    load: () => import("./AccessTokensSection"),
  },
  {
    id: "access-exposure",
    label: "Exposure",
    description: "Reads per client and sensitivity this week.",
    private: true,
    area: "access",
    load: () => import("./AccessExposureSection"),
  },
];
