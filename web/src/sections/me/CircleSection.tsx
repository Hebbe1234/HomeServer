import { fetchCircleLine } from "../../api/circle";
import { CircleNote } from "../../components/CircleNote";
import { CIRCLE_POLL_MS } from "../../hooks/useCircle";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useCopies } from "../home/copies";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  line: string | null;
  now: Date;
}

// Wrapped, so that "nobody is overdue" differs from "no answer yet". Nothing is asked on other days.
const sundayLoad = (signal: AbortSignal) => fetchCircleLine(signal).then((line) => ({ line }));
const otherDays = () => Promise.resolve({ line: null });

/** The hub's sentence cut into who, how often and when you are free; else left whole. */
function parts(line: string): string[] {
  const match = /^(.*?), you usually meet (every .*?)(?:\. You are free (.*?))?\.?$/.exec(line);
  if (!match) return [line];
  const [, who = "", often = "", free] = match;
  // The hub counts in weeks but leaves the unit off "every 5".
  const every = often.replace(/^every (\d+)$/, "every $1 weeks").replace(/\b1 weeks$/, "1 week");
  return [`${who.replace(/\b1 weeks$/, "1 week")} ago`, `usually ${every}`, ...(free ? [`Free ${free}`] : [])];
}

function Mini({ data: { line } }: ViewProps<Data>) {
  if (!line) return null;
  return (
    <section className="mini-section" aria-label="Circle">
      <h2 className="mini-title">Circle</h2>
      {parts(line).map((part) => (
        <p key={part} className="mini-line">
          {part}
        </p>
      ))}
    </section>
  );
}

function Card({ data }: ViewProps<Data>) {
  return <CircleNote line={data.line} now={data.now} />;
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const sunday = now.getDay() === 0;
    const { value: answer, refetch } = usePolledWithRefetch(sunday ? sundayLoad : otherDays, CIRCLE_POLL_MS);
    useCopies("circle", refetch); // told by the circle settings on Admin
    const line = answer?.line ?? null;
    return { data: answer ? { line, now } : null, relevant: sunday && line !== null };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
