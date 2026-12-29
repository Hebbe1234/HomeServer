import { useLayoutEffect, useRef, useState } from "react";

import { deletePage, movePage, type LayoutDoc, type PageEntry } from "../sections/layout";
import { canHaveButton, pageHref } from "../sections/pages";
import { columnsWith, itemsIn, type ColumnSpec } from "./model";
import type { SectionMeta } from "../sections/types";

export interface PageActions {
  rename: (page: PageEntry, label: string) => void;
  button: (page: PageEntry, on: boolean) => void;
  move: (page: PageEntry, delta: -1 | 1) => void;
  remove: (page: PageEntry) => void;
  reset: (column: ColumnSpec) => void;
}

/** The switch and order of a page's button on the home page. */
export function ButtonTools({
  doc,
  page,
  named = false,
  order = true,
  actions,
}: {
  doc: LayoutDoc;
  page: PageEntry;
  /** Say which page in the switch's name, where several share a list. */
  named?: boolean;
  order?: boolean;
  actions: PageActions;
}) {
  // Moving a page reorders the DOM, which can blur the arrow that was pressed.
  const pressed = useRef<HTMLButtonElement | null>(null);
  useLayoutEffect(() => {
    if (pressed.current && document.activeElement === document.body) pressed.current.focus();
    pressed.current = null;
  }, [doc]);
  return (
    <>
      <label className="adm-check">
        <input
          type="checkbox"
          checked={page.button}
          aria-label={named ? `Button on the home page for ${page.label}` : undefined}
          onChange={(e) => actions.button(page, e.target.checked)}
        />{" "}
        Button on the home page
      </label>
      {order && (
        <div className="arr-actions">
          {([-1, 1] as const).map((delta) => {
            const end = movePage(doc, page.id, delta) === doc;
            return (
              // Not `disabled` at the ends: that would drop keyboard focus.
              <button
                key={delta}
                type="button"
                className="adm-btn arr-btn"
                aria-disabled={end}
                onClick={(e) => {
                  if (end) return;
                  pressed.current = e.currentTarget;
                  actions.move(page, delta);
                }}
              >
                {delta < 0 ? "Move button left" : "Move button right"}
              </button>
            );
          })}
        </div>
      )}
    </>
  );
}

function fate(doc: LayoutDoc, page: PageEntry, catalog: SectionMeta[]): string[] {
  const after = deletePage(doc, page.id);
  return itemsIn(doc, page.id, catalog).map(({ meta }) => {
    const places = columnsWith(after, meta.id)
      .map((c) => c.label)
      .join(", ");
    return places ? `${meta.label} stays on ${places}.` : `${meta.label} goes to Not shown.`;
  });
}

function Rename({ page, actions }: { page: PageEntry; actions: PageActions }) {
  const [name, setName] = useState(page.label);
  return (
    <form
      className="arr-actions"
      onSubmit={(e) => {
        e.preventDefault();
        actions.rename(page, name);
      }}
    >
      <input className="net-input arr-input" aria-label="Page name" maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
      <button type="submit" className="adm-btn arr-btn">
        Rename
      </button>
    </form>
  );
}

/** What can be done to a column's page. */
export function PageTools({
  doc,
  column,
  catalog,
  actions,
}: {
  doc: LayoutDoc;
  column: ColumnSpec;
  catalog: SectionMeta[];
  actions: PageActions;
}) {
  const [open, setOpen] = useState(false);
  const [asking, setAsking] = useState<"reset" | "delete" | null>(null);
  const { page } = column;
  // A page of the owner's own has no default to go back to.
  const resettable = !page?.custom;
  const confirm = (yes: string, act: () => void) => (
    <div className="arr-actions">
      <button
        type="button"
        className="adm-btn arr-btn"
        onClick={() => {
          setAsking(null);
          act();
        }}
      >
        {yes}
      </button>
      <button type="button" className="adm-btn arr-btn" onClick={() => setAsking(null)}>
        Cancel
      </button>
    </div>
  );
  return (
    <div className="arr-tools">
      <button type="button" className="arr-fold arr-tools-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        Page settings
      </button>
      {open && (
        <>
          <a className="adm-btn arr-btn" href={page ? pageHref(page.id) : "#/"}>
            Open page
          </a>
          {page && canHaveButton(page.id) && <ButtonTools doc={doc} page={page} actions={actions} />}
          {page?.custom && <Rename key={page.label} page={page} actions={actions} />}
          {resettable && asking !== "reset" && (
            <button type="button" className="adm-btn arr-btn" onClick={() => setAsking("reset")}>
              Reset this page
            </button>
          )}
          {asking === "reset" && (
            <div className="arr-confirm">
              <p>
                {page ? `Reset ${column.label} to how it started?` : "Reset the home page, sidebar and main, to how it started?"}{" "}
                Sections you moved somewhere else stay there too.
              </p>
              {confirm("Yes, reset", () => actions.reset(column))}
            </div>
          )}
          {page?.custom && asking !== "delete" && (
            <button type="button" className="adm-btn arr-btn" onClick={() => setAsking("delete")}>
              Delete page
            </button>
          )}
          {page && asking === "delete" && (
            <div className="arr-confirm">
              <p>Delete {page.label}?</p>
              {fate(doc, page, catalog).map((line) => (
                <p key={line}>{line}</p>
              ))}
              {confirm("Yes, delete", () => actions.remove(page))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
