import type { SectionMeta } from "../types";

export const backlogCatalog: SectionMeta[] = [
  {
    id: "backlog-add",
    label: "Add a task",
    description: "Hand the agents a new task.",
    private: true,
    needsToken: true,
    area: "backlog",
    load: () => import("./BacklogAddSection"),
  },
  {
    id: "backlog-queue",
    label: "Backlog queue",
    description: "The tasks the agents have queued or are working on, with cancel.",
    private: true,
    needsToken: true,
    area: "backlog",
    load: () => import("./BacklogQueueSection"),
  },
];
