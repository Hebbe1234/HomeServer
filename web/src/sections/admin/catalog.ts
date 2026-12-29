import type { SectionMeta } from "../types";

const entry = (id: string, label: string, description: string, load: SectionMeta["load"]): SectionMeta => ({
  id,
  label,
  description,
  private: true,
  area: "admin",
  needsToken: true,
  load,
});

export const adminCatalog: SectionMeta[] = [
  entry("idea-review", "Ideas to review", "One idea at a time: approve, park or reject.", () => import("./IdeaReviewSection")),
  entry("idea-list", "All ideas", "Every open idea, with filters and bulk actions.", () => import("./IdeaListSection")),
  entry("idea-add", "Add idea", "Write a new idea.", () => import("./IdeaAddSection")),
  // Temporary: the panels not yet converted to sections of their own.
  entry("admin-panels", "Admin panels (temporary)", "The other Admin panels, not yet movable one by one.", () => import("./AdminPanelsSection")),
  {
    id: "admin-more",
    label: "Admin links",
    description: "Data completeness, standing orders and the engine room.",
    private: true,
    area: "admin",
    load: () => import("./AdminMoreSection"),
  },
  entry("admin-token", "Undo and token", "Undo the last action, or forget the admin token.", () => import("./AdminTokenSection")),
];
