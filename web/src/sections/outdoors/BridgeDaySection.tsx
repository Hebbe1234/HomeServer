import { BridgeDayNote } from "../../components/BridgeDayNote";
import { useBridgeDays } from "../../hooks/useBridgeDays";
import { defineSection } from "../types";
import { MiniView } from "./mini";

export default defineSection({
  use: () => {
    const data = useBridgeDays();
    return { data, relevant: !!data?.line };
  },
  Mini: ({ data }) => <MiniView title="Bridge day" lines={[data.line]} />,
  Medium: ({ data }) => <BridgeDayNote bridgeDays={data} />,
  Full: ({ data }) => <BridgeDayNote bridgeDays={data} />,
});
