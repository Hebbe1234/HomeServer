import type { Detour } from "../../api/detour";
import { DetourCard, bestDetour } from "../../components/DetourCard";
import { useDetours } from "../../hooks/useDetours";
import { defineSection, type ViewProps } from "../types";
import { some } from "./text";

function Card({ data }: ViewProps<Detour[]>) {
  return <DetourCard detours={data} />;
}

function Mini({ data }: ViewProps<Detour[]>) {
  const best = bestDetour(data);
  if (best === null) return null;
  const errands = best.tasks.length;
  return (
    <section className="mini-section" aria-label="Detour">
      <h2 className="mini-title">Detour</h2>
      <p className="mini-line">
        {best.place}: +{best.minutes} min, {errands} {errands === 1 ? "errand" : "errands"}
      </p>
      <p className="mini-line">{some(best.tasks, 2)}</p>
    </section>
  );
}

export default defineSection<Detour[]>({
  use: () => {
    const detours = useDetours();
    return { data: detours, relevant: bestDetour(detours) !== null };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
