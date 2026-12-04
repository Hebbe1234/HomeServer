import type { ArrItem, ArrShelf } from "../api/arrShelf";

const MAX_TITLES = 3;

function label(item: ArrItem): string {
  const code = item.subtitle.split(" ")[0] ?? "";
  return /^S\d+E\d+$/.test(code) ? `${item.title} ${code}` : item.title;
}

/** "New on your shelf: ..." for what landed in the last 24 h; null when nothing did. */
export function arrShelfText(shelf: ArrShelf | null): string | null {
  if (shelf === null || shelf.stale || shelf.arrived.length === 0) return null;
  const shown = shelf.arrived.slice(0, MAX_TITLES).map(label);
  const more = shelf.arrived.length - shown.length;
  return `New on your shelf: ${shown.join(", ")}${more > 0 ? ` and ${more} more` : ""}`;
}

/** "Media disk 88% full ..." once the media volume is at or over its threshold; else null. */
export function arrDiskText(shelf: ArrShelf | null): string | null {
  const disk = shelf?.disk;
  if (!disk) return null;
  const left =
    disk.days_left === null
      ? ""
      : `, about ${Math.round(disk.days_left)} ${Math.round(disk.days_left) === 1 ? "day" : "days"} left`;
  return `Media disk ${disk.path} ${Math.round(disk.percent)}% full (limit ${Math.round(disk.threshold)}%)${left}`;
}

/** The Day screen's shelf line and media disk warning; renders nothing when both are quiet. */
export function ArrShelfNote({ shelf }: { shelf: ArrShelf | null }) {
  const text = arrShelfText(shelf);
  const disk = arrDiskText(shelf);
  if (text === null && disk === null) return null;
  return (
    <section className="arr-shelf" aria-label="Shelf">
      {text && <p className="arr-shelf-text">{text}</p>}
      {disk && (
        <p className="arr-shelf-disk" role="status">
          {disk}
        </p>
      )}
    </section>
  );
}
