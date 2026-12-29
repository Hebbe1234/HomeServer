import { MeterNote, meterVisible } from "../../components/MeterNote";
import { useMeter } from "../../hooks/useMeter";
import { defineSection } from "../types";
import { MiniView } from "./mini";

/** The hub's line starts "Electricity: "; the title already says so, and the rest is the whole point. */
function withoutPrefix(line: string): string {
  const rest = line.replace(/^Electricity:\s*/, "");
  return rest.charAt(0).toUpperCase() + rest.slice(1);
}

export default defineSection({
  use: () => {
    const data = useMeter();
    return { data, relevant: meterVisible(data) };
  },
  Mini: ({ data }) => <MiniView title="Electricity" lines={[data.line === null ? null : withoutPrefix(data.line)]} />,
  Medium: ({ data }) => <MeterNote meter={data} />,
  Full: ({ data }) => <MeterNote meter={data} />,
});
