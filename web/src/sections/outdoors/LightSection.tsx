import { LightNote } from "../../components/LightNote";
import { useLight } from "../../hooks/useLight";
import { defineSection } from "../types";
import { clock, MiniView } from "./mini";

export default defineSection({
  use: () => {
    const data = useLight();
    return { data, relevant: data?.status === "slot" && data.text !== null };
  },
  Mini: ({ data }) => (
    <MiniView
      title="Best light"
      lines={[
        data.starts_at && data.ends_at ? `${clock(data.starts_at)}-${clock(data.ends_at)}` : data.text,
        data.cloud_pct !== null && data.free_minutes !== null ? `${data.cloud_pct}% cloud, ${data.free_minutes} free minutes` : null,
      ]}
    />
  ),
  Medium: ({ data }) => <LightNote light={data} />,
  Full: ({ data }) => <LightNote light={data} />,
});
