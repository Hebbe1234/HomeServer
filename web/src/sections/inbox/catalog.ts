import type { SectionMeta } from "../types";

export const inboxCatalog: SectionMeta[] = [
  {
    id: "inbox-queue",
    label: "Inbox",
    description: "What was shared to the hub: make a task, archive or dismiss, one at a time.",
    private: true,
    area: "inbox",
    load: () => import("./InboxSection"),
  },
];
