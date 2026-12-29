import { SkyNote } from "../../components/SkyNote";
import { useSky } from "../../hooks/useSky";
import { defineSection } from "../types";
import { clock, MiniView } from "./mini";

export default defineSection({
  use: () => {
    const data = useSky();
    return { data, relevant: data !== null };
  },
  Mini: ({ data }) => (
    <MiniView
      title="Sky tonight"
      lines={[
        `${data.kind === "aurora" ? "Aurora chance" : "Clear stars"} ${clock(data.window_start)}-${clock(data.window_end)}`,
        data.moon_set === null ? null : `Moon sets ${clock(data.moon_set)}`,
        data.free ? "You are free" : "Calendar busy",
      ]}
    />
  ),
  Medium: ({ data }) => <SkyNote sky={data} />,
  Full: ({ data }) => <SkyNote sky={data} />,
});
