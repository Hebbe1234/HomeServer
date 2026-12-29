import { useState } from "react";

import type { MealsWeek } from "../../api/meals";
import { MEALS_HREF } from "../../route";
import { useSectionNow } from "../PageData";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { useWeek } from "./useMeals";
import { isoDay, qtyText, weekDays, type Day } from "./words";

/** How many days, from today, the medium view shows. */
const MEDIUM_DAYS = 3;

interface Data {
  week: MealsWeek;
  today: string;
}

function Days({ days, today }: { days: Day[]; today: string }) {
  const [open, setOpen] = useState<number | null>(null);
  return (
    <ol className="meals-week">
      {days.map(({ date, weekday, recipe, freeText, name }) => (
        <li key={date} className="meals-day" data-today={date === today ? "true" : undefined} aria-current={date === today ? "date" : undefined}>
          <span className="meals-weekday">{weekday}</span>
          {name === null ? (
            <span className="meals-none">Nothing planned</span>
          ) : recipe ? (
            <>
              <button type="button" className="meals-recipe" aria-expanded={open === recipe.id} onClick={() => setOpen(open === recipe.id ? null : recipe.id)}>
                {recipe.name}
              </button>
              {freeText && <span className="meals-note"> {freeText}</span>}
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
      ))}
    </ol>
  );
}

function Mini({ data }: ViewProps<Data>) {
  const days = weekDays(data.week);
  const planned = days.filter((d) => d.name !== null).length;
  const today = days.find((d) => d.date === data.today);
  const next = days.find((d) => d.date > data.today && d.name !== null);
  return (
    <section className="mini-section" aria-label="This week's meals">
      <h2 className="mini-title">This week&apos;s meals</h2>
      <p className="mini-line">
        {planned} of 7 dinners planned
      </p>
      <p className="mini-line">Today: {cut(today?.name ?? "nothing planned", 40)}</p>
      {next && <p className="mini-line">Next: {cut(`${next.weekday}, ${next.name}`, 40)}</p>}
    </section>
  );
}

function Medium({ data }: ViewProps<Data>) {
  const days = weekDays(data.week).filter((d) => d.date >= data.today);
  return (
    <section aria-label="Meal plan">
      <h2 className="mini-title">Meal plan</h2>
      <Days days={days.slice(0, MEDIUM_DAYS)} today={data.today} />
      <p>
        <a href={MEALS_HREF}>Whole week</a>
      </p>
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const week = useWeek();
    const today = isoDay(useSectionNow());
    return { data: week && { week, today }, relevant: !!week && week.plan.length > 0 };
  },
  Mini,
  Medium,
  Full: ({ data }) => <Days days={weekDays(data.week)} today={data.today} />,
});
