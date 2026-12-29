import type { Graveyard } from "../../api/graveyard";
import { GraveyardCard } from "../../components/GraveyardCard";
import { useGraveyard } from "../../hooks/useGraveyard";
import { defineSection, type ViewProps } from "../types";
import { markHandled, useExpiries, useHandled } from "./handled";

const keyOf = (id: string) => `graveyard:${id}`;

function Mini({ data }: ViewProps<Graveyard>) {
  const n = data.tasks.length;
  const worst = [...data.tasks].sort((a, b) => b.postponements - a.postponements)[0];
  return (
    <section className="mini-section" aria-label="Postponed tasks">
      <h2 className="mini-title">Postponed tasks</h2>
      <p className="mini-line">{n === 1 ? "1 task keeps moving" : `${n} tasks keep moving`}</p>
      {worst && (
        <p className="mini-line">
          {worst.content}, moved {worst.postponements} times
        </p>
      )}
    </section>
  );
}

function Card({ data }: ViewProps<Graveyard>) {
  const expiries = useExpiries("graveyard");
  return <GraveyardCard key={expiries} graveyard={data} onHandled={(id) => markHandled(keyOf(id))} />;
}

export default defineSection<Graveyard>({
  use: () => {
    const all = useGraveyard();
    const handled = useHandled();
    const data = all && { ...all, tasks: all.tasks.filter((t) => !handled.has(keyOf(t.id))) };
    return { data, relevant: (data?.tasks.length ?? 0) > 0 };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
