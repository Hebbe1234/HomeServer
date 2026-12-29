import type { MealsToday } from "../../api/meals";
import { DinnerLine } from "../../components/DinnerLine";
import { useMealsToday } from "../../hooks/useMealsToday";
import { defineSection, type ViewProps } from "../types";

function Line({ data }: ViewProps<MealsToday>) {
  return <DinnerLine meals={data} />;
}

export default defineSection<MealsToday>({
  use: () => {
    const meals = useMealsToday();
    return { data: meals, relevant: !!meals && (meals.today !== null || meals.tomorrow !== null) };
  },
  Mini: ({ data }) => (
    <section className="mini-section" aria-label="Dinner">
      <h2 className="mini-title">Dinner</h2>
      {data.today && <p className="mini-line">Today: {data.today.name}</p>}
      {data.tomorrow && <p className="mini-line">Tomorrow: {data.tomorrow.name}</p>}
    </section>
  ),
  Medium: Line,
  Full: Line,
});
