import type { Today } from "../../api/today";
import { SourceNotes } from "../../components/SourceNotes";
import { useSectionNow, useTodayData } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  sources: Today["sources"];
  now: Date;
}

/** Whether SourceNotes has anything to say. */
function troubled(sources: Today["sources"]): boolean {
  return [sources.gcal, sources.todoist].some((info) => info && !info.muted && (!info.available || info.stale));
}

function Card({ data }: ViewProps<Data>) {
  return <SourceNotes sources={data.sources} now={data.now} />;
}

function Mini(props: ViewProps<Data>) {
  return (
    <section className="mini-section" aria-label="Data age">
      <h2 className="mini-title">Data age</h2>
      <Card {...props} />
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const { data } = useTodayData();
    return {
      data: data ? { sources: data.sources, now } : null,
      relevant: data !== null && troubled(data.sources),
    };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
