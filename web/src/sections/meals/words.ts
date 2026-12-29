import type { MealsWeek, Recipe } from "../../api/meals";

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function isoDay(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function qtyText(i: { qty: number; unit: string }): string {
  return [i.qty ? String(i.qty) : "", i.unit].filter(Boolean).join(" ");
}

/** The seven ISO dates of an ISO week label like "2026-W51", Monday first. */
export function daysOf(week: string): string[] {
  const m = /^(\d{4})-W(\d{2})$/.exec(week);
  if (!m) return [];
  const year = Number(m[1]);
  const number = Number(m[2]);
  const jan4 = new Date(Date.UTC(year, 0, 4));
  const mondayWeek1 = jan4.getTime() - ((jan4.getUTCDay() + 6) % 7) * 86_400_000;
  const monday = mondayWeek1 + (number - 1) * 7 * 86_400_000;
  return Array.from({ length: 7 }, (_, i) => new Date(monday + i * 86_400_000).toISOString().slice(0, 10));
}

export interface Day {
  date: string;
  weekday: string;
  recipe: Recipe | undefined;
  freeText: string | null;
  name: string | null;
}

export function weekDays(week: MealsWeek): Day[] {
  const byDay = new Map(week.plan.map((e) => [e.date, e]));
  const recipes = new Map<number, Recipe>(week.recipes.map((r) => [r.id, r]));
  return daysOf(week.week).map((date, i) => {
    const entry = byDay.get(date);
    const recipe = entry?.recipe_id != null ? recipes.get(entry.recipe_id) : undefined;
    const freeText = entry?.free_text ?? null;
    return { date, weekday: WEEKDAYS[i] ?? "", recipe, freeText, name: recipe?.name ?? freeText };
  });
}
