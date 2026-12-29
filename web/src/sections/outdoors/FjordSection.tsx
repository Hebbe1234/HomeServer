import { FjordNote } from "../../components/FjordNote";
import { useFjord } from "../../hooks/useFjord";
import { defineSection } from "../types";
import { MiniView } from "./mini";

export default defineSection({
  use: () => {
    const data = useFjord();
    return { data, relevant: data?.status === "ok" && data.unusual && data.line !== null };
  },
  // The hub's line already names the fjord and the surge, so the title is about the water level.
  Mini: ({ data }) => <MiniView title="Water level" lines={[data.line]} />,
  Medium: ({ data }) => <FjordNote fjord={data} />,
  Full: ({ data }) => <FjordNote fjord={data} />,
});
