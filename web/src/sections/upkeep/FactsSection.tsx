import { confirmFact, type Facts } from "../../api/facts";
import { StillTrueCard } from "../../components/StillTrueCard";
import { useFacts } from "../../hooks/useFacts";
import { sectionHref } from "../../route";
import { defineSection, type ViewProps } from "../types";
import { markHandled, useExpiries, useHandled } from "./handled";

const keyOf = (key: string) => `facts:${key}`;

function Mini({ data }: ViewProps<Facts>) {
  const fact = data.facts.find((f) => f.due);
  return (
    <section className="mini-section" aria-label="Still true?">
      <h2 className="mini-title">Still true?</h2>
      <p className="mini-line">{fact?.label}</p>
      {data.due_count > 1 && <p className="mini-line">+{data.due_count - 1} more</p>}
      <p className="mini-line">
        <a href={sectionHref("facts")}>Check it</a>
      </p>
    </section>
  );
}

function Card({ data }: ViewProps<Facts>) {
  const expiries = useExpiries("facts");
  return (
    <StillTrueCard key={expiries} facts={data} onConfirm={(key) => confirmFact(key).then(() => markHandled(keyOf(key)))} />
  );
}

export default defineSection<Facts>({
  use: () => {
    const all = useFacts();
    const handled = useHandled();
    const facts = all?.facts.filter((f) => !handled.has(keyOf(f.key))) ?? [];
    const data = all && { facts, due_count: facts.filter((f) => f.due).length };
    return { data, relevant: (data?.due_count ?? 0) > 0 };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
