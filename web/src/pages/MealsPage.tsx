import { useEffect, useState } from "react";

import { fetchMealsWeek, pushGrocery, type Recipe, type MealsWeek } from "../api/meals";
import { SourcePage } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

type Push = { state: "idle" } | { state: "sending" } | { state: "done"; created: number; skipped: number } | { state: "failed" };

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function isoDay(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function qtyText(i: { qty: number; unit: string }): string {
  return [i.qty ? String(i.qty) : "", i.unit].filter(Boolean).join(" ");
}

/** The week's dinners Monday to Sunday, the recipes behind them and the grocery list to send to Todoist. */
export default function MealsPage() {
  const now = useNow();
  const [week, setWeek] = useState<MealsWeek | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [push, setPush] = useState<Push>({ state: "idle" });
  const [anchor] = useState(() => new Date());

  useEffect(() => {
    const ctl = new AbortController();
    fetchMealsWeek(anchor, ctl.signal).then(setWeek, () => {
      if (!ctl.signal.aborted) setFailed(true);
    });
    return () => ctl.abort();
  }, [anchor]);

  const send = async () => {
    if (!week) return;
    setPush({ state: "sending" });
    try {
      const r = await pushGrocery(week.week);
      setPush({ state: "done", created: r.created, skipped: r.skipped });
    } catch {
      setPush({ state: "failed" });
    }
  };

  const today = isoDay(now);
  const byDay = new Map((week?.plan ?? []).map((e) => [e.date, e]));
  const recipes = new Map<number, Recipe>((week?.recipes ?? []).map((r) => [r.id, r]));
  const days = week ? daysOf(week.week) : [];

  return (
    <SourcePage
      label="Meal plan"
      now={now}
      error={failed}
      empty={week !== null && week.plan.length === 0}
      emptyText="Nothing planned this week. Ask Claude to plan the week."
    >
      {week && (
        <>
          <ol className="meals-week">
            {days.map((day, i) => {
              const entry = byDay.get(day);
              const recipe = entry?.recipe_id != null ? recipes.get(entry.recipe_id) : undefined;
              const name = recipe?.name ?? entry?.free_text ?? null;
              return (
                <li key={day} className="meals-day" data-today={day === today ? "true" : undefined} aria-current={day === today ? "date" : undefined}>
                  <span className="meals-weekday">{WEEKDAYS[i]}</span>
                  {name === null ? (
                    <span className="meals-none">Nothing planned</span>
                  ) : recipe ? (
                    <>
                      <button type="button" className="meals-recipe" aria-expanded={open === recipe.id} onClick={() => setOpen(open === recipe.id ? null : recipe.id)}>
                        {recipe.name}
                      </button>
                      {entry?.free_text && <span className="meals-note"> {entry.free_text}</span>}
                      {open === recipe.id && (
                        <ul className="meals-ingredients" aria-label={`Ingredients of ${recipe.name}`}>
                          {recipe.ingredients.map((ing) => (
                            <li key={`${ing.name}-${ing.unit}`}>
                              {ing.name} {qtyText(ing)}
                            </li>
                          ))}
                          {recipe.ingredients.length === 0 && <li>No ingredients stored</li>}
                        </ul>
                      )}
                    </>
                  ) : (
                    <span className="meals-text">{name}</span>
                  )}
                </li>
              );
            })}
          </ol>
          {week.grocery.length > 0 && (
            <section className="meals-grocery" aria-label="Grocery list">
              <h2 className="meals-grocery-heading">Grocery list</h2>
              <ul className="meals-grocery-list">
                {week.grocery.map((g) => (
                  <li key={g.text}>{g.text}</li>
                ))}
              </ul>
              <button type="button" className="meals-send" onClick={send} disabled={push.state === "sending"}>
                {push.state === "sending" ? "Sending…" : "Send to Todoist"}
              </button>
              {push.state === "done" && (
                <p className="meals-result" role="status">
                  {push.created === 0 ? "Already in Todoist" : `Sent ${push.created} to Todoist`}
                  {push.created > 0 && push.skipped > 0 ? `, ${push.skipped} were already there` : ""}
                </p>
              )}
              {push.state === "failed" && (
                <p className="meals-result" role="alert">
                  Could not send to Todoist. Try again.
                </p>
              )}
            </section>
          )}
        </>
      )}
    </SourcePage>
  );
}

/** The seven ISO dates of an ISO week label like "2026-W51", Monday first. */
function daysOf(week: string): string[] {
  const m = /^(\d{4})-W(\d{2})$/.exec(week);
  if (!m) return [];
  const year = Number(m[1]);
  const number = Number(m[2]);
  const jan4 = new Date(Date.UTC(year, 0, 4));
  const mondayWeek1 = jan4.getTime() - ((jan4.getUTCDay() + 6) % 7) * 86_400_000;
  const monday = mondayWeek1 + (number - 1) * 7 * 86_400_000;
  return Array.from({ length: 7 }, (_, i) => new Date(monday + i * 86_400_000).toISOString().slice(0, 10));
}
