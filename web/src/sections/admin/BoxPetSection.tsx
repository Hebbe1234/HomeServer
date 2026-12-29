import type { BoxPetData } from "../../api/boxPet";
import { BoxPetArt, BoxPetCard } from "../../components/BoxPet";
import { useBoxPet } from "../../hooks/useBoxPet";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { PanelMedium, PanelMini } from "./panelViews";

const mood = (pet: BoxPetData) => pet.mood.charAt(0).toUpperCase() + pet.mood.slice(1);
const cause = (pet: BoxPetData) => (pet.mood === "happy" ? null : pet.cause);

function Mini({ data }: ViewProps<BoxPetData>) {
  const why = cause(data);
  const streak = `Streak: ${data.streak} ${data.streak === 1 ? "day" : "days"}`;
  return <PanelMini title="The box" lines={[mood(data), ...(why ? [cut(why, 60)] : []), streak]} />;
}

function Medium({ data }: ViewProps<BoxPetData>) {
  return (
    <PanelMedium id="box-pet" title="The box" status={cause(data) ?? mood(data)} link="Meters and streak">
      <BoxPetArt pet={data} size={56} />
    </PanelMedium>
  );
}

export default defineSection<BoxPetData>({
  use: () => {
    const pet = useBoxPet();
    return { data: pet, relevant: pet !== null };
  },
  Mini,
  Medium,
  Full: ({ data }) => <BoxPetCard pet={data} />,
});
