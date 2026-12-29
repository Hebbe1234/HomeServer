import { NatureNote } from "../../components/NatureNote";
import { useNature } from "../../hooks/useNature";
import { defineSection } from "../types";
import { MiniView } from "./mini";

export default defineSection({
  use: () => {
    const data = useNature();
    return { data, relevant: data?.status === "ok" && data.note !== null };
  },
  Mini: ({ data }) => <MiniView title="Nature" lines={[data.note]} />,
  Medium: ({ data }) => <NatureNote nature={data} />,
  Full: ({ data }) => <NatureNote nature={data} />,
});
