import type { ArrItem, ArrShelf } from "../api/arrShelf";
import type { ShelfTrim } from "../api/shelfTrim";
import { MEDIA_STORAGE_HREF } from "../route";

const MAX_TITLES = 3;

function label(item: ArrItem): string {
  const code = item.subtitle.split(" ")[0] ?? "";
  return /^S\d+E\d+$/.test(code) ? `${item.title} ${code}` : item.title;
}

/** The first `max` arrivals by name, and how many are left out. */
export function arrivedTitles(shelf: ArrShelf, max: number): { titles: string[]; more: number } {
  const titles = shelf.arrived.slice(0, max).map(label);
  return { titles, more: shelf.arrived.length - titles.length };
}

/** "New on your shelf: ..." for what landed in the last 24 h; null when nothing did. */
export function arrShelfText(shelf: ArrShelf | null): string | null {
  if (shelf === null || shelf.stale || shelf.arrived.length === 0) return null;
  const { titles, more } = arrivedTitles(shelf, MAX_TITLES);
  return `New on your shelf: ${titles.join(", ")}${more > 0 ? ` and ${more} more` : ""}`;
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

/**
 * "Disk 87 percent: 4 films could free 38 GB": only while the disk guard warns and the shelf has
 * titles worth removing; else null.
 */
export function shelfTrimText(shelf: ArrShelf | null, trim: ShelfTrim | null): string | null {
  const disk = shelf?.disk;
  if (!disk || !trim || trim.stale || trim.candidates.length === 0) return null;
  const n = trim.candidates.length;
  const films = trim.candidates.every((c) => c.service === "radarr");
  const noun = films ? (n === 1 ? "film" : "films") : n === 1 ? "title" : "titles";
  const gb = trim.candidates.reduce((sum, c) => sum + c.size_gb, 0);
  return `Disk ${Math.round(disk.percent)} percent: ${n} ${noun} could free ${Math.round(gb)} GB`;
}

/** The Day screen's shelf line and media disk warning; renders nothing when both are quiet. */
export function ArrShelfNote({ shelf, trim = null }: { shelf: ArrShelf | null; trim?: ShelfTrim | null }) {
  const text = arrShelfText(shelf);
  const disk = arrDiskText(shelf);
  const trimLine = shelfTrimText(shelf, trim);
  if (text === null && disk === null) return null;
  return (
    <section className="arr-shelf" aria-label="Shelf">
      {text && <p className="arr-shelf-text">{text}</p>}
      {disk && (
        <p className="arr-shelf-disk" role="status">
          {disk}
        </p>
      )}
      {trimLine && (
        <p className="arr-shelf-trim">
          <a href={MEDIA_STORAGE_HREF}>{trimLine}</a>
        </p>
      )}
    </section>
  );
}
