import { useEffect, useRef, useState } from "react";

import type { AreaId } from "../sections/layout";
import type { SectionMeta } from "../sections/types";
import type { ColumnSpec, Item } from "./model";
import { Preview } from "./Preview";

export interface ItemPanelProps {
  meta: SectionMeta;
  /** The column it was opened in. */
  column: ColumnSpec;
  item: Item | null;
  /** Its position in that column. */
  at: number;
  count: number;
  /** The page's status or error line, repeated here because the panel can cover it. */
  said: string;
  /** Other columns it could move to, and those without a copy yet. */
  moveTargets: ColumnSpec[];
  copyTargets: ColumnSpec[];
  onMove: (to: AreaId) => void;
  onCopy: (to: AreaId) => void;
  onStep: (delta: -1 | 1) => void;
  onAlways: (always: boolean) => void;
  onRemove: () => void;
  onClose: () => void;
}

type Menu = "move" | "copy" | null;

export function ItemPanel(props: ItemPanelProps) {
  const { meta, column, item, at, count, said, moveTargets, copyTargets, onClose } = props;
  const ref = useRef<HTMLDivElement>(null);
  const [menu, setMenu] = useState<Menu>(null);
  const [preview, setPreview] = useState(false);
  const placed = column.area !== null && item !== null;

  useEffect(() => ref.current?.focus(), []);
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation(); // not also "leave the page"
      close.current();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  const choose = (to: AreaId, act: (to: AreaId) => void) => {
    setMenu(null);
    ref.current?.focus();
    act(to);
  };
  const menuButton = (name: Exclude<Menu, null>, label: string) => (
    <button type="button" className="adm-btn arr-btn" aria-expanded={menu === name} onClick={() => setMenu(menu === name ? null : name)}>
      {label}
    </button>
  );
  const targets = menu === "move" ? moveTargets : menu === "copy" ? copyTargets : [];

  return (
    <div className="arr-panel" role="dialog" aria-label={meta.label} tabIndex={-1} ref={ref}>
      <div className="arr-panel-head">
        <h2 className="arr-panel-title">{meta.label}</h2>
        <button type="button" className="adm-btn arr-btn" onClick={onClose}>
          Close
        </button>
      </div>
      {/* The page's own live line announces it. */}
      <p className="arr-said" aria-hidden="true">
        {said}
      </p>
      {meta.description && <p>{meta.description}</p>}
      <p className="arr-note">{placed ? `On ${column.label}, ${at + 1} of ${count}` : "Not shown anywhere"}</p>
      {placed && (
        <label className="adm-check arr-always">
          <input type="checkbox" checked={item.placement?.always === true} onChange={(e) => props.onAlways(e.target.checked)} />
          <span>
            Always show
            <span className="arr-note">Keep it visible when it has nothing to say</span>
          </span>
        </label>
      )}
      <div className="arr-actions">
        {placed && (
          <>
            {/* Not `disabled` at the ends: that would drop keyboard focus. */}
            <button type="button" className="adm-btn arr-btn" aria-disabled={at === 0} onClick={() => at > 0 && props.onStep(-1)}>
              Move up
            </button>
            <button
              type="button"
              className="adm-btn arr-btn"
              aria-disabled={at === count - 1}
              onClick={() => at < count - 1 && props.onStep(1)}
            >
              Move down
            </button>
          </>
        )}
        {menuButton("move", "Move to...")}
        {placed && copyTargets.length > 0 && menuButton("copy", "Also show on...")}
        {placed && (
          <button type="button" className="adm-btn arr-btn" onClick={props.onRemove}>
            Take off this page
          </button>
        )}
      </div>
      {targets.length > 0 && (
        <div className="arr-actions arr-menu" role="group" aria-label={menu === "move" ? "Move to" : "Also show on"}>
          {targets.map((t) => (
            <button
              key={t.area}
              type="button"
              className="adm-btn arr-btn"
              onClick={() => choose(t.area as AreaId, menu === "move" ? props.onMove : props.onCopy)}
            >
              {t.label}
            </button>
          ))}
        </div>
      )}
      {preview ? (
        <Preview meta={meta} />
      ) : (
        <button type="button" className="adm-btn arr-btn" onClick={() => setPreview(true)}>
          Show preview
        </button>
      )}
    </div>
  );
}
