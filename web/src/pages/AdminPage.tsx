import { useCallback, useEffect, useRef, useState } from "react";

import {
  addIdea,
  AdminError,
  approveAndBreakdown,
  clearAdminToken,
  editIdea,
  fetchChildren,
  fetchIdeas,
  getAdminToken,
  runAction,
  runBulk,
  setAdminToken,
  undoDecision,
  undoLast,
  type Children,
  type Idea,
  type IdeaAction,
} from "../api/admin";
import { omit, REASON_CHIPS, reasonLine, type ReasonChip } from "../reasonChips";
import { Fold } from "../components/Fold";
import { IdeaReviewCard, type Decision } from "../components/IdeaReviewCard";
import {
  applyFilters,
  applyOptimistic,
  dropDecided,
  markDecided,
  NO_FILTERS,
  pruneDecided,
  toggleSelected,
  unmarkDecided,
  withLabels,
  type Decided,
  type Filters,
} from "../adminState";
import { BoxPetHubCard } from "../components/BoxPet";
import DeadCards from "../components/DeadCards";
import DeadSeries from "../components/DeadSeries";
import FactsLedger from "../components/FactsLedger";
import FieldWarnings from "../components/FieldWarnings";
import Papercuts from "../components/Papercuts";
import TapTags from "../components/TapTags";
import CirclePeople from "../components/CirclePeople";
import PruningReview from "../components/PruningReview";
import IdeaAutopsy from "../components/IdeaAutopsy";
import Retyped from "../components/Retyped";
import ShipClockPanel from "../components/ShipClockPanel";
import UnblockDesk from "../components/UnblockDesk";
import ShipWhatIfMarker from "../components/ShipWhatIfMarker";
import TasteLedger from "../components/TasteLedger";
import WishGaps from "../components/WishGaps";
import { BackLink } from "../components/SourcePage";

const POLL_MS = 60_000;

function message(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong";
}

function TokenForm({ notice, onSaved }: { notice: string | null; onSaved: () => void }) {
  const [draft, setDraft] = useState("");
  return (
    <form
      className="adm-token"
      onSubmit={(e) => {
        e.preventDefault();
        if (!draft.trim()) return;
        setAdminToken(draft);
        onSaved();
      }}
    >
      <p>{notice ?? "Enter the admin token to manage ideas. It is kept on this device."}</p>
      <label>
        Admin token
        <input className="net-input" type="password" value={draft} onChange={(e) => setDraft(e.target.value)} />
      </label>
      <button className="adm-btn" type="submit">
        Save token
      </button>
    </form>
  );
}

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

function EditForm({ idea, onDone, onError }: { idea: Idea; onDone: () => void; onError: (m: string) => void }) {
  const [title, setTitle] = useState(idea.title);
  const [epic, setEpic] = useState(idea.epic);
  const [needsHuman, setNeedsHuman] = useState(idea.needs_human);
  return (
    <form
      className="net-edit"
      onSubmit={(e) => {
        e.preventDefault();
        editIdea(idea.number, { title: title.trim(), epic, needs_human: needsHuman }).then(onDone, (err: unknown) =>
          onError(message(err)),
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
      <button className="adm-btn" type="submit">
        Save edit
      </button>
    </form>
  );
}

function AddForm({ onDone, onError }: { onDone: () => void; onError: (m: string) => void }) {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [auto, setAuto] = useState(false);
  return (
    <form
      className="adm-add"
      onSubmit={(e) => {
        e.preventDefault();
        if (!title.trim()) return;
        addIdea({ title: title.trim(), body, auto_breakdown: auto }).then(() => {
          setTitle("");
          setBody("");
          setAuto(false);
          onDone();
        }, (err: unknown) => onError(message(err)));
      }}
    >
      <input className="net-input" aria-label="New idea title" placeholder="New idea" value={title} onChange={(e) => setTitle(e.target.value)} />
      <textarea className="net-input" aria-label="New idea details" placeholder="Details (optional)" value={body} onChange={(e) => setBody(e.target.value)} />
      <label className="adm-check">
        <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> Auto-breakdown
      </label>
      <button className="adm-btn" type="submit">
        Add idea
      </button>
    </form>
  );
}

/** Oldest first; ideas with no known age keep their place after the dated ones. */
function byAge(a: Idea, b: Idea): number {
  const ta = a.created_at ? Date.parse(a.created_at) : Infinity;
  const tb = b.created_at ? Date.parse(b.created_at) : Infinity;
  return ta === tb ? 0 : ta - tb;
}

export default function AdminPage() {
  const [hasToken, setHasToken] = useState(() => getAdminToken() !== null);
  const [notice, setNotice] = useState<string | null>(null);
  const [ideas, setIdeas] = useState<Idea[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [selected, setSelected] = useState<ReadonlySet<number>>(new Set());
  const [expanded, setExpanded] = useState<ReadonlySet<number>>(new Set());
  const [editing, setEditing] = useState<number | null>(null);
  const [reasons, setReasons] = useState<Readonly<Record<number, ReasonChip>>>({});
  const [busy, setBusy] = useState<ReadonlySet<number>>(new Set());
  const [last, setLast] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const refresh = useCallback(() => setTick((t) => t + 1), []);

  const fetchFailed = useRef(false);
  const epoch = useRef(0); // bumped by every action; older list loads are then stale
  // Ideas the owner just decided: hidden from every server list until GitHub has caught up (or the TTL passes).
  const decided = useRef<Decided>(new Map());
  const lastDecision = useRef<{ number: number; auditIds: number[] } | null>(null); // what the card's Undo reverses
  const chain = useRef<Promise<unknown>>(Promise.resolve()); // card decisions go to GitHub one after another
  const partialApproves = useRef<Map<number, number[]>>(new Map()); // approve done, auto-breakdown not yet
  const [undoing, setUndoing] = useState(false);

  const fail = useCallback((e: unknown) => {
    if (e instanceof AdminError && (e.kind === "rejected-token" || e.kind === "missing-token")) {
      clearAdminToken();
      setNotice(e.kind === "rejected-token" ? "The hub rejected that token. Enter it again." : null);
      setHasToken(false);
      return;
    }
    setError(message(e));
  }, []);

  useEffect(() => {
    if (!hasToken) return;
    const c = new AbortController();
    const run = () => {
      const started = epoch.current;
      return fetchIdeas(c.signal).then(
        (list) => {
          if (c.signal.aborted || started !== epoch.current) return;
          const now = Date.now();
          decided.current = pruneDecided(decided.current, list, now);
          setIdeas(dropDecided(list, decided.current, now));
          if (fetchFailed.current) {
            fetchFailed.current = false; // only clear an error a failed fetch put there
            setError(null);
          }
        },
        (e: unknown) => {
          if (c.signal.aborted) return;
          fetchFailed.current = true;
          fail(e);
        },
      );
    };
    void run();
    const timer = setInterval(() => void run(), POLL_MS);
    return () => {
      c.abort();
      clearInterval(timer);
    };
  }, [hasToken, tick, fail]);

  if (!hasToken) {
    return (
      <div className="source-page adm">
        <header className="source-head">
          <BackLink />
          <h1 className="source-title">Admin</h1>
        </header>
        <TokenForm
          notice={notice}
          onSaved={() => {
            setNotice(null);
            setHasToken(true);
            setTick((t) => t + 1);
          }}
        />
      </div>
    );
  }

  // Optional one-tap reason (#1492): sent as a `reason:` line with the next approve/reject, then forgotten.
  const decideWithReason = (n: number, action: "approve" | "reject") => {
    const chip = reasons[n];
    setReasons((r) => omit(r, n));
    act([n], action, chip ? { comment: reasonLine(chip) } : {});
  };

  const act = (numbers: number[], action: IdeaAction, options: { enabled?: boolean; comment?: string } = {}) => {
    setError(null);
    setStatus(null);
    const snapshot = ideas;
    // Show the result now; GitHub needs a few seconds. A poll that started earlier is ignored.
    epoch.current += 1;
    setIdeas((list) => (list ? applyOptimistic(list, numbers, action, options.enabled) : list));
    if (action === "reject") decided.current = markDecided(decided.current, numbers, Date.now());
    setSelected(new Set());
    const setBusyFor = (on: boolean) =>
      setBusy((prev) => {
        const next = new Set(prev);
        for (const n of numbers) {
          if (on) next.add(n);
          else next.delete(n);
        }
        return next;
      });
    setBusyFor(true);
    const restore = (back: ReadonlySet<number>) => {
      decided.current = unmarkDecided(decided.current, [...back]); // the server did not do it: show it again
      if (!snapshot) return;
      setIdeas((list) => {
        const cur = new Map((list ?? []).map((i) => [i.number, i]));
        return snapshot.flatMap((i) => (back.has(i.number) ? [i] : cur.has(i.number) ? [cur.get(i.number) as Idea] : []));
      });
    };
    const failed = (e: unknown) => {
      setBusyFor(false);
      restore(new Set(numbers)); // the server did not do it: put the old state back
      fail(e);
    };
    const done = (text: string) => {
      setBusyFor(false);
      setLast(text);
    }; // the screen is already right; polling reconciles
    if (numbers.length === 1 && numbers[0] !== undefined) {
      const n = numbers[0];
      runAction(n, action, options).then(() => done(`${action} #${n}`), failed);
    } else {
      runBulk(numbers, action, options).then((r) => {
        const bad = r.results.filter((x) => !x.ok);
        if (bad.length > 0) {
          setError(bad.map((x) => `#${x.number}: ${x.error ?? "failed"}`).join("; "));
          restore(new Set(bad.map((x) => x.number)));
        }
        done(`${action} on ${r.succeeded} ideas`);
      }, failed);
    }
  };

  /** A decision from the review card: the screen is already right (the card hides it), the server follows in order. */
  const decide = (number: number, action: Decision): Promise<void> => {
    setError(null);
    setStatus(null);
    const before = ideas?.find((i) => i.number === number);
    epoch.current += 1;
    setIdeas((list) => {
      if (!list) return list;
      if (action === "approve") {
        return applyOptimistic(applyOptimistic(list, [number], "approve"), [number], "auto-breakdown", true);
      }
      return applyOptimistic(list, [number], action, action === "park" ? true : undefined);
    });
    if (action === "reject") decided.current = markDecided(decided.current, [number], Date.now());
    // One at a time: an approve is two audited steps and must stay next to each other, or Undo pops the wrong rows.
    const write: Promise<number[]> = chain.current.then(() =>
      action === "approve"
        ? approveAndBreakdown(number, partialApproves.current.get(number))
        : runAction(number, action, action === "park" ? { enabled: true } : {}).then((r) =>
            r.audit_id === undefined ? [] : [r.audit_id],
          ),
    );
    chain.current = write.catch(() => undefined);
    return write.then(
      (auditIds) => {
        partialApproves.current.delete(number);
        lastDecision.current = { number, auditIds };
      },
      (e: unknown) => {
        decided.current = unmarkDecided(decided.current, [number]);
        // Only this idea goes back to how it was; decisions made since keep their result.
        if (before) {
          setIdeas((list) => {
            if (!list) return list;
            return list.some((i) => i.number === number) ? list.map((i) => (i.number === number ? before : i)) : [...list, before];
          });
        }
        if (e instanceof AdminError && e.partial) {
          partialApproves.current.set(number, e.auditIds); // the retry only needs the breakdown step
          throw new Error(`Approved #${number}, but auto-breakdown failed. Press Approve to retry.`);
        }
        throw e;
      },
    );
  };

  const undoCard = () => {
    const last = lastDecision.current;
    if (!last) return;
    lastDecision.current = null;
    undoDecision(last.auditIds).then(
      () => {
        decided.current = unmarkDecided(decided.current, [last.number]); // only this idea; other rejects stay guarded
        epoch.current += 1;
        refresh(); // the idea has to come back from the server
      },
      (e: unknown) => {
        epoch.current += 1;
        refresh(); // something else may have been reversed: show the real state
        fail(e);
      },
    );
  };

  const undo = () => {
    setUndoing(true);
    setStatus("Undoing…");
    undoLast().then(
      (r) => {
        setUndoing(false);
        setLast(null);
        setStatus(`Undid ${r.action} on #${r.number}`);
        epoch.current += 1;
        decided.current = unmarkDecided(decided.current, [r.number]);
        const present = ideas?.some((i) => i.number === r.number);
        if (present) {
          setIdeas((list) => (list ? list.map((i) => (i.number === r.number ? withLabels(i, r.labels) : i)) : list));
        } else {
          refresh(); // e.g. an undone reject: the idea has to come back from the server
        }
      },
      (e: unknown) => {
        setUndoing(false);
        setStatus(null);
        fail(e);
      },
    );
  };

  const shown = ideas ? applyFilters(ideas, filters) : [];
  const picked = [...selected];
  const inbox = ideas ? ideas.filter((i) => i.status === "inbox").length : 0;

  return (
    <div className="source-page adm">
      <header className="source-head">
        <BackLink />
        <h1 className="source-title">Admin</h1>
        <p className="source-updated">Inbox: {inbox}</p>
      </header>
      <IdeaReviewCard
        queue={(ideas ?? []).filter((i) => i.status === "inbox").sort(byAge)}
        loading={ideas === null && !error}
        onDecide={decide}
        onUndo={undoCard}
      />
      {error && <p className="net-error" role="alert">{error}</p>}
      {status && <p className="adm-sub" role="status">{status}</p>}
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
                <input type="checkbox" aria-label={`Select #${i.number}`} checked={selected.has(i.number)} onChange={() => setSelected(toggleSelected(selected, i.number))} />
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
                    onClick={() => setReasons((r) => (r[i.number] === c.id ? omit(r, i.number) : { ...r, [i.number]: c.id }))}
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
                  onDone={() => {
                    setEditing(null);
                    setLast(`edit #${i.number}`);
                    refresh();
                  }}
                  onError={setError}
                />
              )}
              {expanded.has(i.number) && <ChildList epic={i.number} />}
            </li>
          ))}
        </ul>
      </Fold>
      <Fold title="Add idea">
        <AddForm onDone={refresh} onError={setError} />
      </Fold>
      <BoxPetHubCard />
      <FieldWarnings />
      <FactsLedger />
      <DeadSeries />
      <DeadCards />
      <WishGaps />
      <Papercuts />
      <TapTags />
      <PruningReview />
      <IdeaAutopsy />
      <Retyped />
      <CirclePeople />
      <UnblockDesk />
      <ShipClockPanel />
      <TasteLedger />
      <p className="adm-sub">
        <a href="#/s/gaps">Data completeness</a>: which days each source collected data
      </p>
      <p className="adm-sub">
        <a href="#/s/standing-orders">Standing orders</a>: everything the hub has promised and whether it is armed
      </p>
      <p className="adm-sub">
        <a href="#/engine">Engine room</a>: a live feed of what the hub is doing, with a lamp per source
      </p>
      <Fold title="Undo and token" status={last ? `last: ${last}` : "nothing to undo"}>
        <div className="adm-bar">
          <button className="adm-btn" type="button" onClick={undo} disabled={last === null || undoing}>
            Undo last
          </button>
          {last && <span className="adm-sub">Last: {last}</span>}
          <button
            className="adm-btn"
            type="button"
            onClick={() => {
              clearAdminToken();
              setNotice(null);
              setIdeas(null);
              setHasToken(false);
            }}
          >
            Forget token
          </button>
        </div>
      </Fold>
    </div>
  );
}
