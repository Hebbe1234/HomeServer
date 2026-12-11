import type { ComponentType } from "react";

export type TopicId = "home" | "outdoors" | "me" | "upkeep";

export interface TopicDef {
  id: TopicId;
  label: string;
  /** Loads the topic page's chunk; the page is the default export. */
  load: () => Promise<{ default: ComponentType }>;
}

export const TOPICS: TopicDef[] = [
  { id: "home", label: "Today & home", load: () => import("./topics/HomeTopic") },
  { id: "outdoors", label: "Outdoors", load: () => import("./topics/OutdoorsTopic") },
  { id: "me", label: "Me", load: () => import("./topics/MeTopic") },
  { id: "upkeep", label: "Housekeeping", load: () => import("./topics/UpkeepTopic") },
];
