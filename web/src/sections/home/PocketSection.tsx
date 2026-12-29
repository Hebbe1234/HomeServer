import type { Pocket } from "../../api/pocket";
import { PocketCard } from "../../components/PocketCard";
import { formatClock } from "../../format";
import { usePocket } from "../../hooks/usePocket";
import { inPocketWindow } from "../../pocket";
import { cut } from "../text";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { some } from "./text";

interface Data {
  pocket: Pocket;
  now: Date;
}

function Card({ data }: ViewProps<Data>) {
  return <PocketCard pocket={data.pocket} now={data.now} />;
}

export default defineSection<Data>({
  use: () => {
    const pocket = usePocket();
    const now = useSectionNow();
    return { data: pocket && { pocket, now }, relevant: inPocketWindow(pocket, now) };
  },
  Mini: ({ data }) => (
    <section className="mini-section" aria-label="Take with you">
      <h2 className="mini-title">Take with you</h2>
      <p className="mini-line">
        {some(
          data.pocket.items.map((i) => cut(i.text, 28)),
          3,
        )}
      </p>
      <p className="mini-line">Leave by {formatClock(new Date(data.pocket.leave_by))}</p>
    </section>
  ),
  Medium: Card,
  Full: Card,
});
