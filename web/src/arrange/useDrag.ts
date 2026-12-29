/** Dragging by pointer events, so it works by touch on old phones. HTML5 drag and drop does not. */
import { useCallback, useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";

import type { AreaId } from "../sections/layout";
import { dropIndex, edgeScroll } from "./model";

export interface Drop {
  section: string;
  from: AreaId | null;
  to: AreaId | null;
  /** Position among the target column's shown items, after the source has been removed. */
  index: number;
}

export interface DragSource {
  section: string;
  from: AreaId | null;
  label: string;
}

export interface DragState extends DragSource {
  x: number;
  y: number;
  /** null: outside every column, so letting go cancels. */
  target: Drop | null;
}

/** A press that moves less than this is not a drag. */
const SLOP = 4;

function targetAt(source: DragSource, x: number, y: number): Drop | null {
  const column = document.elementFromPoint(x, y)?.closest<HTMLElement>("[data-arr-column]");
  if (!column) return null;
  const key = column.dataset.arrColumn as string;
  const to = key === "none" ? null : key;
  let index: number;
  if (column.dataset.arrFolded === "true") {
    // Nothing to aim between: it goes last.
    index = Number(column.dataset.arrCount) - (source.from === to ? 1 : 0);
  } else {
    const rows = Array.from(column.querySelectorAll<HTMLElement>("[data-arr-item]"))
      .filter((row) => row.dataset.arrItem !== source.section)
      .map((row) => row.getBoundingClientRect());
    index = dropIndex(rows, y);
  }
  return { section: source.section, from: source.from, to, index };
}

export function useDrag(onDrop: (drop: Drop) => void, onCancel?: () => void) {
  const [drag, setDrag] = useState<DragState | null>(null);
  const handlers = useRef({ onDrop, onCancel });
  useEffect(() => {
    handlers.current = { onDrop, onCancel };
  });
  /** Ends the drag under way without dropping. */
  const stop = useRef<(() => void) | null>(null);
  useEffect(() => () => stop.current?.(), []);

  const start = useCallback((event: ReactPointerEvent<HTMLElement>, source: DragSource) => {
    if (event.button !== 0) return;
    if (stop.current) {
      if (!event.isPrimary) return; // a second finger
      stop.current(); // the old drag's release never arrived
    }
    event.preventDefault(); // no text selection
    const { pointerId, clientX: startX, clientY: startY } = event;
    event.currentTarget.setPointerCapture?.(pointerId);
    let x = startX;
    let y = startY;
    let active = false;
    let frame = 0;

    const show = () => setDrag({ ...source, x, y, target: targetAt(source, x, y) });
    const scroll = () => {
      const { dx, dy } = edgeScroll(x, y, window.innerWidth, window.innerHeight);
      if (dx || dy) {
        window.scrollBy(dx, dy);
        show();
      }
      frame = requestAnimationFrame(scroll);
    };

    /** A second finger is not part of this drag. */
    const mine = (e: PointerEvent) => e.pointerId === pointerId;
    const move = (e: PointerEvent) => {
      if (!mine(e)) return;
      x = e.clientX;
      y = e.clientY;
      if (!active) {
        if (Math.abs(x - startX) < SLOP && Math.abs(y - startY) < SLOP) return;
        active = true;
        frame = requestAnimationFrame(scroll);
      }
      show();
    };
    const finish = () => {
      stop.current = null;
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", lost);
      window.removeEventListener("keydown", key, true);
      setDrag(null);
    };
    const cancel = () => {
      finish();
      if (active) handlers.current.onCancel?.();
    };
    const up = (e: PointerEvent) => {
      if (!mine(e)) return;
      const target = active ? targetAt(source, e.clientX, e.clientY) : null;
      if (!target) return cancel();
      finish();
      handlers.current.onDrop(target);
    };
    const lost = (e: PointerEvent) => {
      if (mine(e)) cancel();
    };
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation(); // not also "leave the page"
      cancel();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", lost);
    window.addEventListener("keydown", key, true);
    stop.current = finish;
  }, []);

  /** Ends the drag under way; nothing is dropped. */
  const abandon = useCallback(() => stop.current?.(), []);

  return { drag, start, abandon };
}
