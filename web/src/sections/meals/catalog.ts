import type { SectionMeta } from "../types";

export const mealsCatalog: SectionMeta[] = [
  {
    id: "meals-week",
    label: "Meals this week",
    description: "Dinners from Monday to Sunday.",
    private: false,
    area: "meals",
    load: () => import("./MealsWeekSection"),
  },
  {
    id: "meals-grocery",
    label: "Grocery list",
    description: "What to buy this week, to send to Todoist.",
    private: false,
    area: "meals",
    load: () => import("./MealsGrocerySection"),
  },
];
