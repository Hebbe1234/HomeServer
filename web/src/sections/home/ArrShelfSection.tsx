import type { ArrShelf } from "../../api/arrShelf";
import type { ShelfTrim } from "../../api/shelfTrim";
import { ArrShelfNote, arrDiskText, arrShelfText, arrivedTitles, shelfTrimText } from "../../components/ArrShelfNote";
import { useArrShelf } from "../../hooks/useArrShelf";
import { useShelfTrim } from "../../hooks/useShelfTrim";
import { defineSection, type ViewProps } from "../types";

interface Data {
  shelf: ArrShelf;
  trim: ShelfTrim | null;
}

function Card({ data }: ViewProps<Data>) {
  return <ArrShelfNote shelf={data.shelf} trim={data.trim} />;
}

function Mini({ data: { shelf, trim } }: ViewProps<Data>) {
  const { titles, more } = arrivedTitles(shelf, 2);
  const disk = shelf.disk;
  const days = disk?.days_left == null ? null : Math.round(disk.days_left);
  const trimLine = shelfTrimText(shelf, trim);
  return (
    <section className="mini-section" aria-label="Shelf">
      <h2 className="mini-title">Shelf</h2>
      {arrShelfText(shelf) !== null && (
        <p className="mini-line">
          New: {titles.join(", ")}
          {more > 0 && ` +${more} more`}
        </p>
      )}
      {disk && (
        <p className="mini-line">
          Disk {Math.round(disk.percent)}% full
          {days !== null && `, ${days} ${days === 1 ? "day" : "days"} left`}
        </p>
      )}
      {/* The disk percent is said above already. */}
      {trimLine && <p className="mini-line">{trimLine.slice(trimLine.indexOf(": ") + 2)}</p>}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const shelf = useArrShelf();
    const trim = useShelfTrim();
    const disk = arrDiskText(shelf);
    return {
      data: shelf && { shelf, trim },
      relevant: arrShelfText(shelf) !== null || disk !== null,
      urgent: disk !== null,
    };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
