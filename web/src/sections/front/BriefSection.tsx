import type { Brief } from "../../api/brief";
import { BriefCard } from "../../components/BriefCard";
import { useBrief } from "../../hooks/useBrief";
import { useDay } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { cut } from "../text";

const MINI_MAX = 90;

/** The same lead as the card's. */
function leadOf(brief: Brief): string {
  const sections = brief.sections;
  return sections?.lead.trim() ? sections.lead : (brief.text.split("\n").find((line) => line.trim() !== "") ?? "");
}

function Mini({ data }: ViewProps<Brief>) {
  return (
    <section className="mini-section" aria-label="Daily brief">
      <h2 className="mini-title">Daily brief</h2>
      <p className="mini-line">{cut(leadOf(data), MINI_MAX)}</p>
    </section>
  );
}

function Card({ data }: ViewProps<Brief>) {
  return <BriefCard brief={data} />;
}

export default defineSection<Brief>({
  use: () => {
    const brief = useBrief();
    const { offset } = useDay();
    return { data: brief, relevant: offset === 0 && brief !== null && brief.text.trim() !== "" };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
