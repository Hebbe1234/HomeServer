import { useEffect, useRef, useState } from "react";

import { AdminError, clearAdminToken, getAdminToken } from "../api/admin";
import { Column } from "../arrange/Column";
import { ItemPanel } from "../arrange/ItemPanel";
import { columnKey, columnsOf, columnsWith, docIndex, itemsIn, matches, type ColumnSpec, type Item } from "../arrange/model";
import { OtherPages } from "../arrange/OtherPages";
import { PageTools, type PageActions } from "../arrange/PageTools";
import { useDrag, type Drop } from "../arrange/useDrag";
import { BackLink } from "../components/SourcePage";
import { TokenForm } from "../components/TokenForm";
import { placementsIn, useLayoutActions, useLayoutContext } from "../hooks/useLayout";
import { ADMIN_HREF } from "../route";
import {
  addCopy,
  addPage,
  deletePage,
  movePage,
  moveSection,
  resetPage,
  setAlways,
  updatePage,
  type AreaId,
  type LayoutDoc,
} from "../sections/layout";

/** Stacked columns start folded, all but the home ones. */
const NARROW = "(max-width: 700px)";

interface Opened {
  section: string;
  from: AreaId | null;
}

const reason = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong");

/** `#/admin/arrange`: every page as a column of its sections. */
export default function ArrangePage() {
  const { doc, catalog, settled, source, canUndo } = useLayoutContext();
  const { save, undo } = useLayoutActions();
  const [hasToken, setHasToken] = useState(() => getAdminToken() !== null);
  const [notice, setNotice] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [name, setName] = useState("");
  const [narrow] = useState(() => window.matchMedia?.(NARROW).matches ?? false);
  const [folds, setFolds] = useState<Record<string, boolean | undefined>>({});
  const [opened, setOpened] = useState<Opened | null>(null);
  const [undoing, setUndoing] = useState(false);
  /** A change built before the undo answers would be saved over it. */
  const undoPending = useRef(false);

  // The newest shown arrangement: two quick changes must build on each other.
  const latest = useRef(doc);
  useEffect(() => {
    latest.current = doc;
  }, [doc]);

  const searching = query.trim() !== "";
  const columns = columnsOf(doc);
  const shownIn = (of: LayoutDoc, area: AreaId | null): Item[] =>
    itemsIn(of, area, catalog).filter((i) => !searching || matches(i.meta, query));
  const labelOfColumn = (of: LayoutDoc, area: AreaId | null) => columnsOf(of).find((c) => c.area === area)?.label ?? "";
  const labelOf = (section: string) => catalog.find((m) => m.id === section)?.label ?? section;

  const failed = (e: unknown) => {
    setStatus("");
    if (e instanceof AdminError && (e.kind === "rejected-token" || e.kind === "missing-token")) {
      clearAdminToken();
      setNotice(e.kind === "rejected-token" ? "The hub rejected that token. Enter it again. The last change was not saved." : null);
      setHasToken(false);
      return;
    }
    // The first reason stands: changes queued behind a failed one only say that it failed.
    setError((old) => old ?? `Not saved. ${reason(e)}`);
  };

  /** Shows and stores a change; does nothing when there is none. */
  const change = (make: (now: LayoutDoc) => LayoutDoc, message: (next: LayoutDoc) => string): boolean => {
    if (undoPending.current) {
      setStatus("Undoing... Make the change again in a moment.");
      return false;
    }
    const next = make(latest.current);
    if (next === latest.current) return false;
    latest.current = next;
    setError(null);
    setStatus(message(next));
    save(next).catch(failed);
    return true;
  };

  const takeOff = (section: string, from: AreaId) => {
    change(
      (now) => moveSection(now, section, from, null, 0),
      (next) => {
        const still = columnsWith(next, section).map((c) => c.label);
        const where = still.length ? `Still on ${still.join(", ")}.` : "It is in Not shown.";
        return `${labelOf(section)} taken off ${labelOfColumn(next, from)}. ${where}`;
      },
    );
  };

  /** To the end of another column. */
  const moveTo = (section: string, from: AreaId | null, to: AreaId) =>
    change(
      (now) => moveSection(now, section, from, to, placementsIn(now, to).length),
      (next) => `${labelOf(section)} moved to ${labelOfColumn(next, to)}.`,
    );

  const drop = ({ section, from, to, index }: Drop) => {
    if (to === null) {
      if (from !== null) takeOff(section, from);
      return;
    }
    const ids = shownIn(latest.current, to).map((i) => i.meta.id);
    if (from === to && ids.indexOf(section) === index) return;
    change(
      (now) => moveSection(now, section, from, to, docIndex(placementsIn(now, to), section, ids, index)),
      (next) => `${labelOf(section)} moved to ${labelOfColumn(next, to)}.`,
    );
  };

  const { drag, start, abandon } = useDrag(drop, () => setStatus("Move cancelled."));

  // A poll can take the section from under the pointer.
  const lost = drag !== null && !itemsIn(doc, drag.from, catalog).some((i) => i.meta.id === drag.section);
  const stopped = lost ? `${drag.label} was moved somewhere else, so the drag stopped.` : null;
  if (stopped && status !== stopped) setStatus(stopped);
  useEffect(() => {
    if (lost) abandon();
  }, [lost, abandon]);

  const step = (section: string, area: AreaId, delta: -1 | 1) => {
    const ids = itemsIn(latest.current, area, catalog).map((i) => i.meta.id);
    const at = ids.indexOf(section) + delta;
    change(
      (now) => moveSection(now, section, area, area, docIndex(placementsIn(now, area), section, ids, at)),
      (next) =>
        `${labelOf(section)} moved ${delta < 0 ? "up" : "down"}, now ${at + 1} of ${ids.length} on ${labelOfColumn(next, area)}.`,
    );
  };

  const pageActions: PageActions = {
    rename: (page, label) => {
      if (!label.trim()) return setError("Give the page a name first.");
      if (label.trim() === page.label) return;
      change(
        (now) => updatePage(now, page.id, { label }),
        () => `${page.label} renamed to ${label.trim()}.`,
      );
    },
    button: (page, on) =>
      change(
        (now) => updatePage(now, page.id, { button: on }),
        () => `The button for ${page.label} is ${on ? "on" : "off"} the home page.`,
      ),
    move: (page, delta) =>
      change(
        (now) => movePage(now, page.id, delta),
        (next) => {
          const buttons = next.pages.filter((p) => p.button);
          const at = buttons.findIndex((p) => p.id === page.id);
          return at < 0
            ? `${page.label} moved ${delta < 0 ? "left" : "right"}.`
            : `${page.label} is now button ${at + 1} of ${buttons.length}.`;
        },
      ),
    remove: (page) =>
      change(
        (now) => deletePage(now, page.id),
        () => `${page.label} deleted.`,
      ),
    reset: (column) =>
      change(
        (now) => resetPage(now, column.page?.id ?? "front", catalog),
        () => `${column.page?.label ?? "The home page"} is back to how it started.`,
      ),
  };

  const createPage = () => {
    if (!name.trim()) return setError("Give the page a name first.");
    const created = change(
      (now) => addPage(now, name).doc,
      () => `${name.trim()} created. It has a button on the home page.`,
    );
    if (created) setName("");
  };

  const undoLast = () => {
    setError(null);
    setStatus("Undoing...");
    undoPending.current = true;
    setUndoing(true);
    const done = () => {
      undoPending.current = false;
      setUndoing(false);
    };
    undo().then(
      () => {
        done();
        setStatus("Undid the last change.");
      },
      (e: unknown) => {
        done();
        failed(e);
      },
    );
  };

  // Where the panel's section is now; a move elsewhere or a failed save can take it from its column.
  const meta = opened && catalog.find((m) => m.id === opened.section);
  let panel: { column: ColumnSpec; items: Item[] } | null = null;
  if (opened && meta) {
    const holds = (c: ColumnSpec) => itemsIn(doc, c.area, catalog).some((i) => i.meta === meta);
    const column = columns.find((c) => c.area === opened.from && holds(c)) ?? columns.find(holds);
    if (column) panel = { column, items: itemsIn(doc, column.area, catalog) };
  }

  const close = () => {
    const key = columnKey(panel?.column.area ?? null);
    const item = opened && `[data-arr-column="${key}"] [data-arr-item="${opened.section}"] .arr-name`;
    if (item) document.querySelector<HTMLElement>(item)?.focus();
    setOpened(null);
  };

  /** The panel's button goes away with the item, so focus moves on to what is left in the column. */
  const takeOffAndMoveOn = (section: string, column: ColumnSpec, items: Item[]) => {
    const next = items[items.findIndex((i) => i.meta.id === section) + 1]?.meta.id;
    const within = `[data-arr-column="${columnKey(column.area)}"]`;
    if (undoPending.current) return takeOff(section, column.area as AreaId);
    const target =
      document.querySelector<HTMLElement>(`${within} [data-arr-item="${next}"] .arr-name`) ??
      document.querySelector<HTMLElement>(`${within} .arr-fold`);
    target?.focus();
    setOpened(null);
    takeOff(section, column.area as AreaId);
  };

  if (!hasToken) {
    return (
      <div className="source-page">
        <header className="source-head">
          <BackLink />
          <h1 className="source-title">Arrange pages</h1>
        </header>
        <TokenForm
          purpose="arrange pages"
          notice={notice}
          onSaved={() => {
            setNotice(null);
            setError(null);
            setHasToken(true);
          }}
        />
      </div>
    );
  }

  const found = searching ? catalog.filter((m) => matches(m, query)) : [];
  return (
    <div className={drag ? "arr-page arr-dragging" : "arr-page"}>
      <header className="source-head">
        <BackLink />
        <a className="back-link arr-to-admin" href={ADMIN_HREF}>
          Admin
        </a>
        <h1 className="source-title">Arrange pages</h1>
        <p className="arr-note">Drag a section by ≡ to another place, or tap its name. Changes save at once.</p>
      </header>
      <div className="arr-bar">
        <button type="button" className="adm-btn arr-btn" disabled={!canUndo || undoing} onClick={undoLast}>
          Undo
        </button>
        <p className="arr-status" role="status">
          {status}
        </p>
        {error && (
          <p className="net-error arr-error" role="alert">
            {error}
          </p>
        )}
      </div>
      {!settled ? (
        <p className="empty">Loading…</p>
      ) : (
        <>
          {source !== "hub" && <p className="source-stale">The hub cannot be reached, so changes cannot be saved right now.</p>}
          <div className="arr-forms">
            <input
              type="search"
              className="net-input arr-input"
              aria-label="Find a section"
              placeholder="Find a section"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <form
              className="arr-actions"
              onSubmit={(e) => {
                e.preventDefault();
                createPage();
              }}
            >
              <input
                className="net-input arr-input"
                aria-label="Name of a new page"
                placeholder="Name of a new page"
                maxLength={40}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <button type="submit" className="adm-btn arr-btn">
                New page
              </button>
            </form>
          </div>
          {searching && (
            <ul className="arr-found">
              {found.map((m) => (
                <li key={m.id}>
                  {m.label}:{" "}
                  {columnsWith(doc, m.id)
                    .map((c) => c.label)
                    .join(", ") || "Not shown"}
                </li>
              ))}
              {found.length === 0 && <li>No section matches.</li>}
            </ul>
          )}
          <div className="arr-columns">
            {columns.map((column) => {
              const key = columnKey(column.area);
              const items = shownIn(doc, column.area);
              const open = searching
                ? items.length > 0
                : (folds[key] ?? (!narrow || column.area === "front:side" || column.area === "front:main"));
              return (
                <Column
                  key={key}
                  column={column}
                  doc={doc}
                  items={items}
                  open={open}
                  onFold={() => setFolds({ ...folds, [key]: !open })}
                  dim={searching && items.length === 0}
                  dragged={drag?.from === column.area ? drag.section : null}
                  moving={drag?.section ?? null}
                  line={drag?.target && drag.target.to === column.area ? drag.target.index : null}
                  onOpen={(section) => setOpened({ section, from: column.area })}
                  onHandle={(event, item) => {
                    if (undoPending.current) return setStatus("Undoing...");
                    setOpened(null);
                    start(event, { section: item.meta.id, from: column.area, label: item.meta.label });
                  }}
                >
                  {column.area !== null && <PageTools doc={doc} column={column} catalog={catalog} actions={pageActions} />}
                </Column>
              );
            })}
          </div>
          <OtherPages doc={doc} actions={pageActions} />
        </>
      )}
      {meta && panel && (
        <ItemPanel
          key={meta.id}
          meta={meta}
          column={panel.column}
          said={error ?? status}
          item={panel.items.find((i) => i.meta === meta) ?? null}
          at={panel.items.findIndex((i) => i.meta === meta)}
          count={panel.items.length}
          moveTargets={columns.filter((c) => c.area !== null && c.area !== panel.column.area)}
          copyTargets={columns.filter((c) => c.area !== null && !columnsWith(doc, meta.id).some((w) => w.area === c.area))}
          onMove={(to) => {
            setOpened({ section: meta.id, from: to });
            moveTo(meta.id, panel.column.area, to);
          }}
          onCopy={(to) =>
            change(
              (now) => addCopy(now, meta.id, to),
              (next) => `${meta.label} also shows on ${labelOfColumn(next, to)}.`,
            )
          }
          onStep={(delta) => step(meta.id, panel.column.area as AreaId, delta)}
          onAlways={(always) =>
            change(
              (now) => setAlways(now, panel.column.area as AreaId, meta.id, always),
              () => `Always show is ${always ? "on" : "off"} for ${meta.label} on ${panel.column.label}.`,
            )
          }
          onRemove={() => takeOffAndMoveOn(meta.id, panel.column, panel.items)}
          onClose={close}
        />
      )}
      {drag && (
        <div className="arr-ghost" aria-hidden="true" style={{ left: drag.x, top: drag.y }}>
          {drag.label}
        </div>
      )}
    </div>
  );
}
