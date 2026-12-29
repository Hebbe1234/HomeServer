import { saveCheckin, type Checkins } from "../../api/checkin";
import { CheckinNote } from "../../components/CheckinNote";
import { isoDate } from "../../format";
import { useCheckins } from "../../hooks/useCheckins";
import { useDay, useSectionNow, useTodayData } from "../PageData";
import { defineSection, type ViewProps } from "../types";

function Card({ data }: ViewProps<Checkins>) {
  return <CheckinNote today={data.today} save={saveCheckin} />;
}

export default defineSection<Checkins>({
  use: () => {
    const now = useSectionNow();
    const { offset } = useDay();
    const { data: today } = useTodayData();
    const checkins = useCheckins();
    return { data: checkins, relevant: offset === 0 && today?.date === isoDate(now) };
  },
  Mini: Card,
  Medium: Card,
  Full: Card,
});
