import type { Graveyard } from "../../api/graveyard";
import { GraveyardCard } from "../../components/GraveyardCard";
import { useGraveyard } from "../../hooks/useGraveyard";
import { defineSection, type ViewProps } from "../types";
import { markHandled, useExpiries, useHandled } from "./handled";

const keyOf = (id: string) => `graveyard:${id}`;

/** fetchGraveyard asks for at most this many, so a full answer is a floor and not the count. */
const ASKED_FOR = 5;

interface Stuck extends Graveyard {
  capped: boolean;
}

function count({ tasks, capped }: Stuck): string {
  const n = tasks.length;
  if (capped) return `${n} or more tasks keep moving`;
  return n === 1 ? "1 task keeps moving" : `${n} tasks keep moving`;
}

function Mini({ data }: ViewProps<Stuck>) {
  const worst = [...data.tasks].sort((a, b) => b.postponements - a.postponements)[0];
  return (
    <section className="mini-section" aria-label="Postponed tasks">
      <h2 className="mini-title">Postponed tasks</h2>
      <p className="mini-line">{count(data)}</p>
      {worst && (
        <p className="mini-line">
          {worst.content}, moved {worst.postponements} times
        </p>
      )}
    </section>
  );
}

function Card({ data }: ViewProps<Stuck>) {
  const expiries = useExpiries("graveyard");
  return <GraveyardCard key={expiries} graveyard={data} onHandled={(id) => markHandled(keyOf(id))} />;
}

export default defineSection<Stuck>({
  use: () => {
    const all = useGraveyard();
    const handled = useHandled();
    const data = all && {
      ...all,
      tasks: all.tasks.filter((t) => !handled.has(keyOf(t.id))),
      capped: all.tasks.length >= ASKED_FOR,
    };
    return { data, relevant: (data?.tasks.length ?? 0) > 0 };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
