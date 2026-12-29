import type { SectionMeta } from "../types";

export const devCatalog: SectionMeta[] = [
  {
    id: "dev-counts",
    label: "Dev counts",
    description: "Backlog, ideas and pull requests merged in the last 24 hours",
    private: false,
    area: "github",
    folds: false,
    load: () => import("./DevCountsSection"),
  },
  {
    id: "dev-history",
    label: "Dev history",
    description: "Backlog and merged pull requests per day",
    private: false,
    area: "github",
    folds: false,
    load: () => import("./DevHistorySection"),
  },
  {
    id: "claude-usage",
    label: "Claude usage",
    description: "Claude tokens and estimated cost, with the change",
    private: false,
    area: "github",
    folds: false,
    load: () => import("./ClaudeUsageSection"),
  },
  {
    id: "agent-yield",
    label: "Agent yield",
    description: "What each agent shipped for its tokens over four weeks",
    private: false,
    area: "github",
    folds: false,
    load: () => import("./AgentYieldSection"),
  },
];
