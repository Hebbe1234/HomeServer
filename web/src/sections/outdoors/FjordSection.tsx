import { FjordNote } from "../../components/FjordNote";
import { useFjord } from "../../hooks/useFjord";
import { defineSection } from "../types";
import { MiniView } from "./mini";

export default defineSection({
  use: () => {
    const data = useFjord();
    return { data, relevant: data?.status === "ok" && data.unusual && data.line !== null };
  },
  Mini: ({ data }) => (
    <MiniView title="Fjord" lines={[data.line, data.level_cm === null ? null : `Level ${data.level_cm} cm`]} />
  ),
  Medium: ({ data }) => <FjordNote fjord={data} />,
  Full: ({ data }) => <FjordNote fjord={data} />,
});
