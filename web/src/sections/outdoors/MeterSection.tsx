import { MeterNote, meterVisible } from "../../components/MeterNote";
import { useMeter } from "../../hooks/useMeter";
import { defineSection } from "../types";
import { MiniView } from "./mini";

export default defineSection({
  use: () => {
    const data = useMeter();
    return { data, relevant: meterVisible(data) };
  },
  Mini: ({ data }) => (
    <MiniView
      title="Electricity"
      lines={[
        data.line,
        data.forecast_month_dkk === null ? null : `Forecast ${Math.round(data.forecast_month_dkk)} DKK this month`,
      ]}
    />
  ),
  Medium: ({ data }) => <MeterNote meter={data} />,
  Full: ({ data }) => <MeterNote meter={data} />,
});
