import { useEffect, useRef, useState } from "react";

import { editIdea, fetchChildren, type ActionResult, type Children, type Idea } from "../../api/admin";
import { applyFilters, NO_FILTERS, toggleSelected, type Filters } from "../../adminState";
import { Fold } from "../../components/Fold";
import ShipWhatIfMarker from "../../components/ShipWhatIfMarker";
import { REASON_CHIPS } from "../../reasonChips";
import { sectionHref } from "../../route";
import { usePageArea } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { act, decideWithReason, edited, message, setError, toggleReason, useIdeas, visitNow, type IdeasState, type UndoRows } from "./ideas";
import { Messages } from "./Messages";

interface Data {
  state: IdeasState;
}

const NONE: ReadonlySet<number> = new Set();

function Select<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T | null;
  options: T[];
  onChange: (v: T | null) => void;
}) {
  return (
    <label className="adm-filter">
      {label}
      <select className="net-input" value={value ?? ""} onChange={(e) => onChange((e.target.value || null) as T | null)}>
        <option value="">Any</option>
        {options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    </label>
  );
}

function triState(label: string, value: boolean | null, onChange: (v: boolean | null) => void) {
  return (
    <Select
      label={label}
      value={value === null ? null : value ? "yes" : "no"}
      options={["yes", "no"]}
      onChange={(v) => onChange(v === null ? null : v === "yes")}
    />
  );
}

function ChildList({ epic }: { epic: number }) {
  const [data, setData] = useState<Children | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const c = new AbortController();
    fetchChildren(epic, c.signal).then(setData, (e: unknown) => {
      if (!c.signal.aborted) setError(message(e));
    });
    return () => c.abort();
  }, [epic]);
  if (error) return <p className="net-error" role="alert">{error}</p>;
  if (!data) return <p className="adm-sub">Loading children…</p>;
  return (
    <div className="adm-children">
      <p className="adm-sub">
        {data.closed} of {data.total} done
      </p>
      <ul>
        {data.children.map((c) => (
          <li key={c.number}>
            <a href={c.url}>#{c.number}</a> {c.title} <span className="net-tag">{c.state}</span>
            {c.pr_url && (
              <>
                {" "}
                <a href={c.pr_url}>PR</a>
              </>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function EditForm({ idea, onDone, onError }: { idea: Idea; onDone: (undo: UndoRows | null) => void; onError: (m: string) => void }) {
  const [title, setTitle] = useState(idea.title);
  const [epic, setEpic] = useState(idea.epic);
  const [needsHuman, setNeedsHuman] = useState(idea.needs_human);
  const [sending, setSending] = useState(false);
  const busy = useRef(false); // set at once: a second PATCH would become what Undo last names
  return (
    <form
      className="net-edit"
      onSubmit={(e) => {
        e.preventDefault();
        if (busy.current) return;
        busy.current = true;
        setSending(true);
        // Undo restores labels, not the title: only a changed flag can be taken back.
        const relabels = epic !== idea.epic || needsHuman !== idea.needs_human;
        const keepsTitle = title.trim() !== idea.title;
        const undoable = ({ audit_id }: ActionResult): UndoRows | null =>
          relabels && audit_id !== undefined
            ? { verb: "edit", ids: [audit_id], numbers: [idea.number], keepsTitle }
            : null;
        editIdea(idea.number, { title: title.trim(), epic, needs_human: needsHuman }).then(
          (result) => onDone(undoable(result)), // the form closes
          (err: unknown) => {
            busy.current = false;
            setSending(false);
            onError(message(err));
          },
        );
      }}
    >
      <input className="net-input" aria-label={`Title for #${idea.number}`} value={title} onChange={(e) => setTitle(e.target.value)} />
      <label className="adm-check">
        <input type="checkbox" checked={epic} onChange={(e) => setEpic(e.target.checked)} /> Epic
      </label>
      <label className="adm-check">
        <input type="checkbox" checked={needsHuman} onChange={(e) => setNeedsHuman(e.target.checked)} /> Needs human
      </label>
      <button className="adm-btn" type="submit" disabled={sending}>
        Save edit
      </button>
    </form>
  );
}

/** The filters, selection and open rows belong to this copy of the list. */
function List({ data }: ViewProps<Data>) {
  const { ideas, error, reasons, busy, acted } = data.state;
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  // A selection is over once any copy has acted: its ideas may be gone or decided.
  const [chosen, setChosen] = useState<{ at: number; numbers: ReadonlySet<number> }>({ at: acted, numbers: NONE });
  const selected = chosen.at === acted ? chosen.numbers : NONE;
  const [expanded, setExpanded] = useState<ReadonlySet<number>>(new Set());
  const [editing, setEditing] = useState<number | null>(null);
  const shown = ideas ? applyFilters(ideas, filters) : [];
  const picked = [...selected];
  const visit = visitNow(); // a form cannot outlive the visit it was drawn on
  return (
    <>
      <Messages rank={1} />
      <Fold title="All ideas" status={ideas === null ? "loading" : `${shown.length} open`}>
        <div className="adm-filters">
          <Select label="Origin" value={filters.origin} options={["agent", "owner", "papercut"]} onChange={(origin) => setFilters({ ...filters, origin })} />
          <Select label="Status" value={filters.status} options={["inbox", "breakdown", "parked", "ready"]} onChange={(s) => setFilters({ ...filters, status: s })} />
          {triState("Epic", filters.epic, (epic) => setFilters({ ...filters, epic }))}
          {triState("Needs human", filters.needsHuman, (needsHuman) => setFilters({ ...filters, needsHuman }))}
        </div>
        {picked.length > 0 && (
          <div className="adm-bulk" role="group" aria-label="Bulk actions">
            <span>{picked.length} selected</span>
            <button className="adm-btn" type="button" onClick={() => act(picked, "approve")}>Approve selected</button>
            <button className="adm-btn" type="button" onClick={() => act(picked, "park", { enabled: true })}>Park selected</button>
            <button className="adm-btn" type="button" onClick={() => act(picked, "auto-breakdown", { enabled: true })}>Breakdown selected</button>
            <button className="adm-btn" type="button" onClick={() => act(picked, "reject")}>Reject selected</button>
            <ShipWhatIfMarker ideas={picked.length} />
          </div>
        )}
        {picked.length === 0 && <ShipWhatIfMarker ideas={1} />}
        {ideas === null && !error && <p className="empty">Loading…</p>}
        {ideas !== null && shown.length === 0 && <p className="empty">No ideas match</p>}
        <ul className="net-list" aria-label="All ideas">
          {shown.map((i) => (
            <li key={i.number} className="net-item" data-status={i.status}>
              <label className="adm-check">
                <input type="checkbox" aria-label={`Select #${i.number}`} checked={selected.has(i.number)} onChange={() => setChosen({ at: acted, numbers: toggleSelected(selected, i.number) })} />
                <a href={i.url}>#{i.number}</a> {i.title}
              </label>
              <p>
                {[
                  i.origin,
                  i.status,
                  i.labels.includes("auto-breakdown") && "auto-breakdown",
                  i.labels.includes("parked") && i.status !== "parked" && "parked",
                  i.epic && "epic",
                  i.needs_human && "needs human",
                ]
                  .filter(Boolean)
                  .join(", ")}
              </p>
              <div className="adm-reasons" role="group" aria-label={`Reason for #${i.number}`}>
                {REASON_CHIPS.map((c) => (
                  <button
                    key={c.id}
                    className="adm-chip"
                    type="button"
                    aria-pressed={reasons[i.number] === c.id}
                    onClick={() => toggleReason(i.number, c.id)}
                  >
                    {c.label}
                  </button>
                ))}
              </div>
              <div className="net-actions">
                <button className="adm-btn" type="button" disabled={busy.has(i.number)} onClick={() => decideWithReason(i.number, "approve")}>Approve</button>
                <button className="adm-btn" type="button" disabled={busy.has(i.number)} onClick={() => decideWithReason(i.number, "reject")}>Reject</button>
                <button className="adm-btn" type="button" disabled={busy.has(i.number)} onClick={() => act([i.number], "park", { enabled: !i.labels.includes("parked") })}>Park</button>
                <button
                  className="adm-btn"
                  type="button"
                  aria-pressed={i.labels.includes("auto-breakdown")}
                  disabled={busy.has(i.number)}
                  onClick={() => act([i.number], "auto-breakdown", { enabled: !i.labels.includes("auto-breakdown") })}
                >
                  Auto-breakdown
                </button>
                <button className="adm-btn" type="button" onClick={() => setEditing(editing === i.number ? null : i.number)}>Edit</button>
                {i.epic && (
                  <button
                    className="adm-btn"
                    type="button"
                    aria-expanded={expanded.has(i.number)}
                    onClick={() => setExpanded(toggleSelected(expanded, i.number))}
                  >
                    Children
                  </button>
                )}
              </div>
              {editing === i.number && (
                <EditForm
                  idea={i}
                  onDone={(undo) => {
                    setEditing(null);
                    edited(visit, undo);
                  }}
                  onError={(m) => setError(visit === visitNow() ? m : `#${i.number}: ${m}`)}
                />
              )}
              {expanded.has(i.number) && <ChildList epic={i.number} />}
            </li>
          ))}
        </ul>
      </Fold>
    </>
  );
}

function Mini({ data }: ViewProps<Data>) {
  const { ideas, error } = data.state;
  let count = error ? "Could not load ideas" : "Loading…";
  if (ideas) count = ideas.length === 1 ? "1 idea open" : `${ideas.length} ideas open`;
  return (
    <section className="mini-section" aria-label="All ideas">
      <h2 className="mini-title">Ideas</h2>
      <p className="mini-line">{count}</p>
      <p className="mini-line">
        <a href={sectionHref("idea-list")}>All ideas</a>
      </p>
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const state = useIdeas();
    const own = usePageArea() === "admin";
    const known = own || state.ideas !== null || state.error !== null;
    return { data: known ? { state } : null, relevant: known };
  },
  Mini,
  Medium: List,
  Full: List,
});
