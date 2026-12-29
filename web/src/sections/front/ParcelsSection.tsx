import { isActive, type Parcel } from "../../api/parcels";
import { ParcelCard } from "../../components/ParcelCard";
import { useParcelList } from "../parcels/useParcelList";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  parcels: Parcel[];
  now: Date;
}

function Card({ data }: ViewProps<Data>) {
  return <ParcelCard parcels={data.parcels} now={data.now} />;
}

function Full(props: ViewProps<Data>) {
  return (
    <>
      <Card {...props} />
      <a className="mini-open" href="#/parcels">
        Parcels page
      </a>
    </>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const { parcels } = useParcelList();
    return { data: parcels ? { parcels, now } : null, relevant: parcels?.some(isActive) ?? false };
  },
  Mini: Card,
  Medium: Card,
  Full,
});
