import { NoveltyNote } from "../../components/NoveltyNote";
import { useNovelty } from "../../hooks/useNovelty";
import { defineSection } from "../types";
import { MiniView } from "./mini";

export default defineSection({
  use: () => {
    const data = useNovelty();
    return { data, relevant: data?.status === "ok" && data.note !== null };
  },
  Mini: ({ data }) => (
    <MiniView
      title="Novelty"
      lines={[
        `${data.low_weeks} quiet weeks in a row`,
        data.nudge ? `Try ${data.nudge.title} at ${data.nudge.venue}` : null,
      ]}
    />
  ),
  Medium: ({ data }) => <NoveltyNote novelty={data} />,
  Full: ({ data }) => <NoveltyNote novelty={data} />,
});
