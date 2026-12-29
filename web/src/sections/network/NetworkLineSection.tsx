import type { LineQuality } from "../../api/line";
import { LineCard } from "../../components/LineCard";
import { defineSection, type ViewProps } from "../types";
import { useLine } from "./useNetwork";

const Full = ({ data }: ViewProps<LineQuality>) => <LineCard line={data} />;

function Mini({ data }: ViewProps<LineQuality>) {
  return (
    <section className="mini-section" aria-label="Internet line">
      <h2 className="mini-title">Internet line</h2>
      <p className="mini-line">{data.verdict ?? "The line looks fine this week."}</p>
    </section>
  );
}

export default defineSection<LineQuality>({
  use: () => {
    const line = useLine();
    // A disabled line, or one without data, has nothing to say.
    return { data: line, relevant: line !== null && line.status === "ok" };
  },
  Mini,
  Medium: Full,
  Full,
});
