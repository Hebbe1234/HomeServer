import { fetchCheckins, saveCheckin, type CheckinInput, type Checkins } from "../../api/checkin";
import { CheckinNote } from "../../components/CheckinNote";
import { isoDate } from "../../format";
import { CHECKIN_POLL_MS } from "../../hooks/useCheckins";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useCopies } from "../home/copies";
import { useDay, useSectionNow, useTodayData } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  today: Checkins["today"];
  save: typeof saveCheckin;
}

function Card({ data }: ViewProps<Data>) {
  const { today, save } = data;
  // The card reads `today` once, so an answer got elsewhere starts it again.
  const key = today ? `${today.date} ${today.mood} ${today.energy} ${today.note ?? ""}` : "none";
  return <CheckinNote key={key} today={today} save={save} />;
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const { offset } = useDay();
    const { data: day } = useTodayData();
    const { value, refetch } = usePolledWithRefetch(fetchCheckins, CHECKIN_POLL_MS);
    const saved = useCopies("checkin", refetch);
    const save = (input: CheckinInput) =>
      saveCheckin(input).then((entry) => {
        saved();
        return entry;
      });
    return {
      data: value ? { today: value.today, save } : null,
      relevant: offset === 0 && day?.date === isoDate(now),
    };
  },
  Mini: Card,
  Medium: Card,
  Full: Card,
});
