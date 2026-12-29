import type { PointerEvent, ReactNode } from "react";

import type { AreaId, LayoutDoc } from "../sections/layout";
import { columnKey, columnsWith, type ColumnSpec, type Item } from "./model";

function Lock() {
  return (
    <span className="arr-lock" role="img" aria-label="Private">
      <svg width="12" height="14" viewBox="0 0 12 14" aria-hidden="true">
        <path d="M3 6V4a3 3 0 0 1 6 0v2" fill="none" stroke="currentColor" strokeWidth="1.5" />
        <rect x="1" y="6" width="10" height="7" fill="currentColor" />
      </svg>
    </span>
  );
}

/** The places a section is also on, besides this one. */
function elsewhere(doc: LayoutDoc, section: string, area: AreaId | null): string {
  if (area === null) return "";
  return columnsWith(doc, section)
    .filter((c) => c.area !== area)
    .map((c) => c.label)
    .join(", ");
}

export interface ColumnProps {
  column: ColumnSpec;
  doc: LayoutDoc;
  items: Item[];
  open: boolean;
  onFold: () => void;
  dim: boolean;
  /** The section being dragged, when it comes from this column. */
  dragged: string | null;
  /** The section being dragged from anywhere: a copy here does not count as a row either. */
  moving: string | null;
  /** Where the dragged section would land here. */
  line: number | null;
  onOpen: (section: string) => void;
  onHandle: (event: PointerEvent<HTMLElement>, item: Item) => void;
  children?: ReactNode;
}

export function Column({ column, doc, items, open, onFold, dim, dragged, moving, line, onOpen, onHandle, children }: ColumnProps) {
  const rows: ReactNode[] = [];
  const marker = <li key="line" className="arr-line" aria-hidden="true" />;
  let place = 0;
  for (const item of items) {
    const { id, label } = item.meta;
    if (id !== moving) {
      // The order of "Not shown" is fixed, so it gets no line.
      if (line === place && column.area !== null) rows.push(marker);
      place += 1;
    }
    const also = elsewhere(doc, id, column.area);
    rows.push(
      <li key={id} className={id === dragged ? "arr-item arr-dragged" : "arr-item"} data-arr-item={id}>
        <span
          className="arr-handle"
          aria-hidden="true"
          title="Drag"
          onPointerDown={(e) => onHandle(e, item)}
          onContextMenu={(e) => e.preventDefault()}
        >
          ≡
        </span>
        <button type="button" className="arr-name" onClick={() => onOpen(id)}>
          {label}
        </button>
        {item.meta.private && <Lock />}
        {(item.placement?.always || also) && (
          <span className="arr-marks">
            {item.placement?.always && <span className="arr-mark">Always show</span>}
            {also && <span className="arr-mark">also on {also}</span>}
          </span>
        )}
      </li>,
    );
  }
  if (line !== null && line >= place && column.area !== null) rows.push(marker);

  const classes = ["arr-column", dim ? "arr-dim" : "", line !== null ? "arr-over" : ""].filter(Boolean).join(" ");
  return (
    <section
      className={classes}
      aria-label={column.label}
      data-arr-column={columnKey(column.area)}
      data-arr-folded={!open}
      data-arr-count={items.length}
    >
      <h2 className="arr-title">
        <button type="button" className="arr-fold" aria-expanded={open} onClick={onFold}>
          {column.label} <span className="arr-count">({items.length})</span>
        </button>
      </h2>
      {open && (
        <>
          <ul className="arr-items">{rows}</ul>
          {items.length === 0 && (
            <p className="arr-empty">
              {column.area === null ? "Every section is on a page." : "Nothing here. Drag a section in, or use Move to..."}
            </p>
          )}
          {children}
        </>
      )}
    </section>
  );
}
