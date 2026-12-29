import type { Moot } from "../../api/moot";
import { MootCard } from "../../components/MootCard";
import { useMoot } from "../../hooks/useMoot";
import { defineSection, type ViewProps } from "../types";

function Full() {
  return <MootCard />;
}

function Mini({ data }: ViewProps<Moot>) {
  return (
    <section className="mini-section" aria-label="Already done">
      <h2 className="mini-title">Already done?</h2>
      <p className="mini-line">{data.title}</p>
    </section>
  );
}

export default defineSection<Moot>({
  use: () => {
    const { moot } = useMoot();
    return { data: moot, relevant: moot !== null };
  },
  Mini,
  Medium: Full,
  Full,
});
