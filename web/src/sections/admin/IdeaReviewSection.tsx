import { IdeaReviewCard } from "../../components/IdeaReviewCard";
import type { Idea } from "../../api/admin";
import { sectionHref } from "../../route";
import { usePageArea } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { decide, inboxOf, reviewMemory, undoCard, useIdeas, type IdeasState } from "./ideas";
import { Messages } from "./Messages";

interface Data {
  state: IdeasState;
  queue: Idea[];
  /** The keys a, p and r work: only on the Admin page. */
  keys: boolean;
}

/** The longest title a sidebar line takes. */
const TITLE = 60;

function Card({ data, keys }: { data: Data; keys: boolean }) {
  return (
    <>
      <IdeaReviewCard
        queue={data.queue}
        loading={data.state.ideas === null && !data.state.error}
        onDecide={decide}
        onUndo={undoCard}
        keys={keys}
        memory={reviewMemory(data.state)}
      />
      <Messages rank={0} />
    </>
  );
}

function Mini({ data }: ViewProps<Data>) {
  const waiting = data.queue.filter((i) => !data.state.handled.has(i.number));
  const oldest = waiting[0];
  let count = waiting.length === 1 ? "1 idea to decide" : `${waiting.length} ideas to decide`;
  if (waiting.length === 0) count = "No ideas waiting";
  if (data.state.ideas === null) count = data.state.error ? "Could not load ideas" : "Loading…";
  const title = oldest && (oldest.title.length > TITLE ? `${oldest.title.slice(0, TITLE).trimEnd()}…` : oldest.title);
  return (
    <section className="mini-section" aria-label="Ideas to review">
      <h2 className="mini-title">Ideas to review</h2>
      <p className="mini-line">{count}</p>
      {title && (
        <p className="mini-line">
          <a href={sectionHref("idea-review")}>{title}</a>
        </p>
      )}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const state = useIdeas();
    const own = usePageArea() === "admin";
    const queue = inboxOf(state.ideas);
    const known = own || state.ideas !== null || state.error !== null;
    const something =
      queue.some((i) => !state.handled.has(i.number)) ||
      state.lastDecision !== null ||
      state.failure !== null ||
      state.error !== null;
    return {
      data: known ? { state, queue, keys: own } : null,
      relevant: own || something,
      showWhenAlways: true,
    };
  },
  Mini,
  Medium: ({ data }) => (
    <>
      <h2 className="mini-title">Ideas to review</h2>
      <Card data={data} keys={false} />
    </>
  ),
  Full: ({ data }) => <Card data={data} keys={data.keys} />,
});
