import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";

import { fetchLayout, LayoutConflictError, parseDoc, saveLayout, undoLayout, type HubLayout } from "../api/layout";
import { defaultLayout, mergeLayout, type AreaId, type LayoutDoc, type PageEntry } from "../sections/layout";
import { BUILTIN_PAGES } from "../sections/pages";
import type { SectionMeta } from "../sections/types";
import { usePolled } from "./usePolled";

export const LAYOUT_POLL_MS = 60_000;
const STORAGE_KEY = "homeserver.layout";

export interface UseLayout {
  /** Always merged with the catalog. */
  doc: LayoutDoc;
  version: number | null;
  canUndo: boolean;
  source: "hub" | "device" | "default";
}

export interface LayoutActions {
  /** Shows `doc` at once and stores it on the hub. Rejects when it was not stored. */
  save: (doc: LayoutDoc) => Promise<void>;
  undo: () => Promise<void>;
  /** An undo has not answered yet: a change built now would be saved over it. */
  isUndoing: () => boolean;
}

interface LayoutValue extends UseLayout {
  catalog: SectionMeta[];
  /** The hub has answered, or failed to, at least once. */
  settled: boolean;
  /** As `isUndoing`, for drawing. */
  undoing: boolean;
}

/** An undo that changed nothing; unlike a failed write it leaves what is queued behind it alone. */
const NOTHING_TO_UNDO = "Nothing to undo";

const LayoutContext = createContext<LayoutValue | null>(null);
const ActionsContext = createContext<LayoutActions | null>(null);

function readCopy(): LayoutDoc | null {
  try {
    return parseDoc(JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null"));
  } catch {
    return null;
  }
}

/** What this device would draw before the hub has answered. */
export function deviceLayout(catalog: SectionMeta[]): LayoutDoc {
  try {
    return mergeLayout(readCopy(), catalog);
  } catch {
    return defaultLayout(catalog);
  }
}

function writeCopy(doc: LayoutDoc | null): void {
  try {
    if (doc) localStorage.setItem(STORAGE_KEY, JSON.stringify(doc));
    else localStorage.removeItem(STORAGE_KEY);
  } catch {
    // no storage: the next start begins from the default
  }
}

/** What the hub (or the device) last said. */
interface Saved {
  doc: LayoutDoc | null;
  version: number | null;
  canUndo: boolean;
  source: UseLayout["source"];
}

function firstSaved(): Saved {
  const doc = readCopy();
  return { doc, version: null, canUndo: false, source: doc ? "device" : "default" };
}

/** Holds the arrangement for every section below it, and keeps it in step with the hub. */
export function LayoutProvider({ catalog, children }: { catalog: SectionMeta[]; children: ReactNode }) {
  const [saved, setSaved] = useState<Saved>(firstSaved);
  /** The document being saved; shown instead of the saved one until the hub has answered. */
  const [draft, setDraft] = useState<LayoutDoc | null>(null);
  const [settled, setSettled] = useState(false);
  // Held here and not by the Arrange page, which can be left and opened again meanwhile.
  const [undoing, setUndoing] = useState(false);
  const undoPending = useRef(false);

  const version = useRef<number | null>(null);
  const queue = useRef<Promise<void>>(Promise.resolve());
  const pending = useRef(0);
  const failures = useRef(0);
  /** Moves on when a write starts and ends; a poll answer from before that is out of date. */
  const writes = useRef(0);

  const apply = useCallback((answer: HubLayout) => {
    version.current = answer.version;
    writeCopy(answer.doc);
    const next: Saved = { doc: answer.doc, version: answer.version, canUndo: answer.can_undo, source: "hub" };
    // An unchanged answer keeps the old object, so the sections do not redraw every minute.
    setSaved((old) => (JSON.stringify(old) === JSON.stringify(next) ? old : next));
  }, []);

  const poll = useCallback(
    async (signal: AbortSignal) => {
      const started = writes.current;
      try {
        const answer = await fetchLayout(signal);
        if (!signal.aborted && writes.current === started && pending.current === 0) apply(answer);
      } finally {
        if (!signal.aborted) setSettled(true);
      }
      return null;
    },
    [apply],
  );
  usePolled(poll, LAYOUT_POLL_MS);

  /** Runs writes one at a time. One that was asked for before an earlier one failed is dropped. */
  const enqueue = useCallback(
    (send: () => Promise<HubLayout>): Promise<void> => {
      const failedBefore = failures.current;
      pending.current += 1;
      writes.current += 1;
      const run = queue.current.then(async () => {
        try {
          if (failures.current !== failedBefore) {
            throw new Error("An earlier change could not be saved, so this one was not either");
          }
          apply(await send());
        } catch (error) {
          const nothingToUndo = error instanceof Error && error.message === NOTHING_TO_UNDO;
          if (failures.current === failedBefore && !nothingToUndo) {
            if (error instanceof LayoutConflictError) await fetchLayout().then(apply, () => {});
            failures.current += 1;
            setDraft(null); // back to the last saved document
          }
          throw error;
        } finally {
          pending.current -= 1;
          writes.current += 1;
          if (pending.current === 0) setDraft(null);
        }
      });
      queue.current = run.catch(() => {});
      return run;
    },
    [apply],
  );

  const actions = useMemo<LayoutActions>(
    () => ({
      save: (doc) => {
        setDraft(doc);
        return enqueue(async () => {
          try {
            return await saveLayout(version.current, doc);
          } catch (error) {
            if (!(error instanceof LayoutConflictError)) throw error;
            throw new LayoutConflictError(
              "The arrangement changed somewhere else. The current one is shown now; make the change again.",
            );
          }
        });
      },
      undo: () => {
        undoPending.current = true;
        setUndoing(true);
        return enqueue(() => {
          if (version.current === null) return Promise.reject(new Error(NOTHING_TO_UNDO));
          return undoLayout(version.current);
        }).finally(() => {
          undoPending.current = false;
          setUndoing(false);
        });
      },
      isUndoing: () => undoPending.current,
    }),
    [enqueue],
  );

  const shown = draft ?? saved.doc;
  const doc = useMemo(() => {
    try {
      return mergeLayout(shown, catalog);
    } catch (error) {
      console.error("Unreadable arrangement", error);
      return defaultLayout(catalog);
    }
  }, [shown, catalog]);

  const value = useMemo<LayoutValue>(
    () => ({ doc, version: saved.version, canUndo: saved.canUndo, source: saved.source, catalog, settled, undoing }),
    [doc, saved, catalog, settled, undoing],
  );

  return (
    <ActionsContext.Provider value={actions}>
      <LayoutContext.Provider value={value}>{children}</LayoutContext.Provider>
    </ActionsContext.Provider>
  );
}

/** Everything about the arrangement, for the components that draw it. */
export function useLayoutContext(): LayoutValue {
  const value = useContext(LayoutContext);
  if (!value) throw new Error("LayoutProvider is missing");
  return value;
}

export function useLayout(): UseLayout {
  const { doc, version, canUndo, source } = useLayoutContext();
  return { doc, version, canUndo, source };
}

export function useLayoutActions(): LayoutActions {
  const actions = useContext(ActionsContext);
  if (!actions) throw new Error("LayoutProvider is missing");
  return actions;
}

/** The sections placed in an area, as a list even for an area name nothing was saved under. */
export function placementsIn(doc: LayoutDoc, area: AreaId) {
  return Object.prototype.hasOwnProperty.call(doc.areas, area) ? (doc.areas[area] ?? []) : [];
}

/** A page a guest would find empty: sections can be arranged on it, it has some, and all are private. */
export function emptyForGuest(doc: LayoutDoc, catalog: SectionMeta[], page: PageEntry): boolean {
  if (!page.custom && !BUILTIN_PAGES.find((p) => p.id === page.id)?.movable) return false;
  const placed = placementsIn(doc, page.id).flatMap((p) => catalog.find((m) => m.id === p.section) ?? []);
  return placed.length > 0 && placed.every((m) => m.private);
}

/** Whether any section in these areas reads useTodayData(); pass it to PageData. */
export function useNeedsToday(areas: AreaId[]): boolean {
  const { doc, catalog } = useLayoutContext();
  return areas.some((area) =>
    placementsIn(doc, area).some((p) => catalog.some((m) => m.id === p.section && m.today === true)),
  );
}
