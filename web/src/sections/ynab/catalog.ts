import type { SectionMeta } from "../types";

const ynab = { private: true, area: "ynab", folds: false } as const;

export const ynabCatalog: SectionMeta[] = [
  {
    id: "ynab-left",
    label: "Left to spend",
    description: "What is left to spend this month, and how far the month and the spending have come.",
    ...ynab,
    load: () => import("./YnabLeftSection"),
  },
  {
    id: "ynab-wishes",
    label: "Cooling-off drawer",
    description: "Wishes waiting out their cooling-off days, and a form for a new one.",
    ...ynab,
    load: () => import("./YnabWishesSection"),
  },
  {
    id: "ynab-notes",
    label: "Money notes",
    description: "Personal inflation and lumpy months in a line each.",
    ...ynab,
    load: () => import("./YnabNotesSection"),
  },
  {
    id: "ynab-groups",
    label: "Budget groups",
    description: "What is left in each category group, with a bar per category.",
    ...ynab,
    load: () => import("./YnabGroupsSection"),
  },
  {
    id: "ynab-accounts",
    label: "Accounts",
    description: "Account balances and their total.",
    ...ynab,
    load: () => import("./YnabAccountsSection"),
  },
  {
    id: "ynab-upcoming",
    label: "Next 14 days",
    description: "Scheduled money in and out over the next two weeks.",
    ...ynab,
    load: () => import("./YnabUpcomingSection"),
  },
  {
    id: "ynab-subscriptions",
    label: "Subscriptions",
    description: "Detected subscriptions, price rises and ones not used lately.",
    ...ynab,
    load: () => import("./YnabSubscriptionsSection"),
  },
];
