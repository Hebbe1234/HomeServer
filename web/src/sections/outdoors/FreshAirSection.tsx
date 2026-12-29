import { FreshAirNote } from "../../components/FreshAirNote";
import { useFreshAir } from "../../hooks/useFreshAir";
import { defineSection } from "../types";
import { MiniView } from "./mini";

export default defineSection({
  use: () => {
    const data = useFreshAir();
    return { data, relevant: !!data?.text };
  },
  Mini: ({ data }) => <MiniView title="Fresh air" lines={[data.text]} />,
  Medium: ({ data }) => <FreshAirNote freshAir={data} />,
  Full: ({ data }) => <FreshAirNote freshAir={data} />,
});
