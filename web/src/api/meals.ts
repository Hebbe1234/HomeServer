// Types mirror the hub's /meals endpoints (src/homeserver/api/meals.py).

export interface Dinner {
  date: string; // ISO date
  name: string; // the recipe's name, or the free text
  recipe_id: number | null;
}

export interface MealsToday {
  today: Dinner | null;
  tomorrow: Dinner | null;
}

export interface Ingredient {
  name: string;
  qty: number;
  unit: string;
}

export interface Recipe {
  id: number;
  name: string;
  servings: number;
  ingredients: Ingredient[];
  notes: string;
}

export interface PlanEntry {
  date: string;
  recipe_id: number | null;
  free_text: string | null;
}

export interface GroceryItem {
  name: string;
  qty: number;
  unit: string;
  text: string;
}

export interface MealsWeek {
  week: string; // ISO week, "2026-W51"
  plan: PlanEntry[];
  recipes: Recipe[];
  grocery: GroceryItem[];
}

export interface PushResult {
  week: string;
  created: number;
  skipped: number;
}

const TIMEOUT_MS = 15_000;

function withTimeout(signal?: AbortSignal): AbortSignal {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  return signal ? AbortSignal.any([signal, timeout]) : timeout;
}

async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal: withTimeout(signal) });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return (await response.json()) as T;
}

/** Tonight's dinner and tomorrow's. Rejects on any failure. */
export async function fetchMealsToday(signal?: AbortSignal): Promise<MealsToday> {
  const body = await getJson<Partial<MealsToday>>("/meals/today", signal);
  if (typeof body !== "object" || body === null || !("today" in body) || !("tomorrow" in body)) {
    throw new Error("the hub's answer is not a meals report");
  }
  return body as MealsToday;
}

/** Monday and Sunday (ISO dates) of the ISO week containing `day`, plus the week's label. */
export function weekOf(day: Date): { week: string; days: string[] } {
  const d = new Date(Date.UTC(day.getFullYear(), day.getMonth(), day.getDate()));
  const dow = (d.getUTCDay() + 6) % 7; // Monday = 0
  const monday = new Date(d.getTime() - dow * 86_400_000);
  const thursday = new Date(monday.getTime() + 3 * 86_400_000);
  const jan1 = Date.UTC(thursday.getUTCFullYear(), 0, 1);
  const number = Math.floor((thursday.getTime() - jan1) / (7 * 86_400_000)) + 1;
  const days = Array.from({ length: 7 }, (_, i) =>
    new Date(monday.getTime() + i * 86_400_000).toISOString().slice(0, 10),
  );
  return { week: `${thursday.getUTCFullYear()}-W${String(number).padStart(2, "0")}`, days };
}

/** The week's plan, the recipes and the grocery preview. Rejects on any failure. */
export async function fetchMealsWeek(day: Date, signal?: AbortSignal): Promise<MealsWeek> {
  const { week, days } = weekOf(day);
  const [plan, recipes, grocery] = await Promise.all([
    getJson<PlanEntry[]>(`/meals/plan?from=${days[0]}&to=${days[6]}`, signal),
    getJson<Recipe[]>("/meals/recipes", signal),
    getJson<{ items: GroceryItem[] }>(`/meals/grocery?week=${week}`, signal),
  ]);
  return { week, plan, recipes, grocery: grocery.items };
}

/** Send the week's grocery list to Todoist. Throws on any failure. */
export async function pushGrocery(week: string, signal?: AbortSignal): Promise<PushResult> {
  const response = await fetch(`/meals/grocery/push?week=${encodeURIComponent(week)}`, {
    method: "POST",
    signal: withTimeout(signal),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return (await response.json()) as PushResult;
}
