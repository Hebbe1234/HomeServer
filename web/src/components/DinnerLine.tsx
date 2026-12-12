import type { MealsToday } from "../api/meals";
import { MEALS_HREF } from "../route";

/** One quiet line "Dinner: <name>" linking to the week; nothing when no dinner is planned. */
export function DinnerLine({ meals }: { meals: MealsToday | null }) {
  if (meals === null || (meals.today === null && meals.tomorrow === null)) return null;
  return (
    <section className="dinner-line" aria-label="Dinner">
      <a className="dinner-line-link" href={MEALS_HREF}>
        {meals.today ? `Dinner: ${meals.today.name}` : `Dinner tomorrow: ${meals.tomorrow?.name ?? ""}`}
      </a>
      {meals.today && meals.tomorrow && (
        <span className="dinner-line-next"> · tomorrow: {meals.tomorrow.name}</span>
      )}
    </section>
  );
}
