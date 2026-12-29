import { BridgeDayNote } from "../../components/BridgeDayNote";
import { useBridgeDays } from "../../hooks/useBridgeDays";
import { defineSection } from "../types";
import { MiniView } from "./mini";

export default defineSection({
  use: () => {
    const data = useBridgeDays();
    return { data, relevant: !!data?.line };
  },
  // The hub's line says "is a bridge day", so the title is about the time off instead.
  Mini: ({ data }) => <MiniView title="Time off" lines={[data.line]} />,
  Medium: ({ data }) => <BridgeDayNote bridgeDays={data} />,
  Full: ({ data }) => <BridgeDayNote bridgeDays={data} />,
});
