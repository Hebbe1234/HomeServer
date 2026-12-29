/**
 * The ideas on GitHub and what has been done to them: one store for every section that shows or acts on
 * them (idea-review, idea-list, idea-add, admin-token and the Admin page's header), so that copies agree
 * and one decision reaches the hub once. Agents build what is approved here: change with care.
 */
import { useEffect, useState, useSyncExternalStore } from "react";

import {
  AdminError,
  approveAndBreakdown,
  fetchIdeas,
  getAdminToken,
  onAdminTokenChange,
  ADMIN_TOKEN_KEY,
  runAction,
  runBulk,
  undoDecision,
  undoLast,
  type Idea,
  type IdeaAction,
} from "../../api/admin";
import type { Decision, ReviewMemory } from "../../components/IdeaReviewCard";
import {
  applyOptimistic,
  dropDecided,
  markDecided,
  pruneDecided,
  unmarkDecided,
  withLabels,
  type Decided,
} from "../../adminState";
import { omit, reasonLine, type ReasonChip } from "../../reasonChips";
import { useAdminToken } from "../adminToken";

const POLL_MS = 60_000;

export function message(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong";
}

export interface UndoRows {
  verb: string;
  /** The audit rows written, oldest first, and the idea each belongs to. */
  ids: number[];
  numbers: number[];
  /** An edit that also renamed: undo restores labels only. */
  keepsTitle?: boolean;
}

export interface IdeasState {
  ideas: Idea[] | null;
  error: string | null;
  status: string | null;
  /** The one-tap reason chosen per idea, sent with its next approve or reject. */
  reasons: Readonly<Record<number, ReasonChip>>;
  busy: ReadonlySet<number>;
  /** What "Undo last" names. */
  last: string | null;
  /** What Undo would reverse under that name; null exactly when `last` is. */
  lastRows: UndoRows | null;
  undoing: boolean;
  /** The review card's decision and the audit rows its Undo reverses: one value, so they cannot differ. */
  lastDecision: { number: number; action: Decision; auditIds: number[] } | null;
  /** Ideas the review card has dealt with. */
  handled: ReadonlySet<number>;
  /** Why the review card's last decision failed. */
  failure: string | null;
  /** Grows with every row or bulk action: a selection made before it is over. */
  acted: number;
}

const EMPTY: IdeasState = {
  ideas: null,
  error: null,
  status: null,
  reasons: {},
  busy: new Set(),
  last: null,
  lastRows: null,
  undoing: false,
  lastDecision: null,
  handled: new Set(),
  failure: null,
  acted: 0,
};

let state = EMPTY;
let fetchFailed = false;
let epoch = 0; // bumped by every action; older list loads are then stale
let session = 0; // bumped when the token goes; answers to requests sent before it are ignored
let visit = 0; // bumped when the last section leaves; a later answer must not offer an Undo there
// Ideas the owner just decided: hidden from every server list until GitHub has caught up (or the TTL passes).
let decided: Decided = new Map();
let chain: Promise<unknown> = Promise.resolve(); // card decisions go to GitHub one after another
const partialApproves = new Map<number, number[]>(); // approve done, auto-breakdown not yet

const listeners = new Set<() => void>();
const notify = () => listeners.forEach((listener) => listener());
function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
function set(patch: Partial<IdeasState>): void {
  state = { ...state, ...patch };
  notify();
}
function setIdeas(change: (list: Idea[] | null) => Idea[] | null): void {
  set({ ideas: change(state.ideas) });
}
function toggled(of: ReadonlySet<number>, numbers: readonly number[], on: boolean): ReadonlySet<number> {
  const next = new Set(of);
  for (const n of numbers) {
    if (on) next.add(n);
    else next.delete(n);
  }
  return next;
}
const setBusy = (numbers: readonly number[], on: boolean) => set({ busy: toggled(state.busy, numbers, on) });

export const setError = (error: string | null) => set({ error });

// The token's own actions, handed over by the sections that use this store.
let auth: { reject: (used?: string) => void; forget: () => void } = { reject: () => {}, forget: () => {} };

/** A failure that reaches a later visit has lost its context: say which ideas it is about. */
function named(numbers: readonly number[], text: string): string {
  if (numbers.every((n) => new RegExp(`#${n}\\b`).test(text))) return text;
  return `${numbers.map((n) => `#${n}`).join(", ")}: ${text}`;
}

/** `about`: the ideas to name, when the screen the action was taken on is gone. */
function fail(e: unknown, about: readonly number[] = []): void {
  if (e instanceof AdminError && (e.kind === "rejected-token" || e.kind === "missing-token")) {
    if (e.kind === "rejected-token") auth.reject(e.token);
    else if (getAdminToken() === null) auth.forget();
    // A token saved since the request was sent stays, and the failure is shown like any other.
    if (getAdminToken() === null) return;
  }
  setError(named(about, message(e)));
}

// Polling: only while a section that shows the list is on screen.
let watchers = 0;
let users = 0;
let poll: { stop: () => void } | null = null;

function stopPolling(): void {
  poll?.stop();
  poll = null;
}

// Called once the next load has answered.
let waiting: (() => void)[] = [];
function reloaded(): void {
  const due = waiting;
  waiting = [];
  due.forEach((then) => then());
}

function startPolling(): void {
  stopPolling();
  const c = new AbortController();
  const run = () => {
    const started = epoch;
    return fetchIdeas(c.signal).then(
      (list) => {
        if (c.signal.aborted) return;
        if (started !== epoch) return reloaded();
        const now = Date.now();
        decided = pruneDecided(decided, list, now);
        setIdeas(() => dropDecided(list, decided, now));
        if (fetchFailed) {
          fetchFailed = false; // only clear an error a failed fetch put there
          setError(null);
        }
        reloaded();
      },
      (e: unknown) => {
        if (c.signal.aborted) return;
        fetchFailed = true;
        reloaded(); // what is on screen already shows what was done
        fail(e);
      },
    );
  };
  const timer = setInterval(() => void run(), POLL_MS);
  poll = {
    stop: () => {
      c.abort();
      clearInterval(timer);
    },
  };
  void run();
}

/** Load the list again, if anyone is looking at it. */
export function refresh(): void {
  if (watchers > 0 && getAdminToken() !== null) startPolling();
}

/**
 * A write sent on an earlier visit has worked. This visit's list may be from before it: show the result
 * here too, and keep the ideas busy until a fresh list has answered, so none can be decided twice.
 */
function landed(numbers: readonly number[], change: (list: Idea[]) => Idea[]): void {
  epoch += 1;
  setIdeas((list) => (list ? change(list) : list));
  const release = () => setBusy(numbers, false);
  if (watchers === 0 || getAdminToken() === null) return release(); // the next visit loads afresh
  waiting.push(release);
  startPolling();
}

/** The last section has left: what was only on the screen goes; guards and half-done approvals stay. */
function leave(): void {
  visit += 1;
  state = { ...EMPTY, busy: state.busy, undoing: state.undoing };
  fetchFailed = false;
}

export const visitNow = () => visit;

/** Forgets everything but half-done approvals: a retry must never write a second approve row. */
function clear(): void {
  session += 1;
  epoch += 1;
  stopPolling();
  decided = new Map();
  fetchFailed = false;
  waiting = [];
  state = EMPTY;
  notify();
}

function tokenChanged(): void {
  if (getAdminToken() === null) clear();
  else if (watchers > 0 && !poll) startPolling();
}
onAdminTokenChange(tokenChanged);
window.addEventListener("storage", (event) => {
  if (event.key === null || event.key === ADMIN_TOKEN_KEY) tokenChanged(); // another tab
});

/** For tests. */
export function resetIdeas(): void {
  clear();
  partialApproves.clear();
  chain = Promise.resolve();
  watchers = 0;
  users = 0;
}

/**
 * The store, and a claim on it while the caller is mounted. `watch: false` for a section that acts
 * on ideas but does not show the list: it keeps the state alive without asking the hub for it.
 */
export function useIdeas({ watch = true }: { watch?: boolean } = {}): IdeasState {
  const { token, reject, forget } = useAdminToken();
  const hasToken = token !== null;
  useEffect(() => {
    if (!hasToken) return;
    auth = { reject, forget };
    users += 1;
    if (watch) {
      watchers += 1;
      if (watchers === 1) startPolling();
    }
    return () => {
      users -= 1;
      if (watch) {
        watchers -= 1;
        if (watchers === 0) {
          stopPolling();
          reloaded(); // nobody is left to load for
        }
      }
      if (users === 0) leave();
    };
  }, [hasToken, watch, reject, forget]);
  return useSyncExternalStore(subscribe, () => state);
}

// The error and status lines are drawn once on a screen, by the section highest on the Admin page.
const hosts = new Set<{ rank: number }>();

export function useMessageHost(rank: number): boolean {
  const [me] = useState(() => ({ rank }));
  useEffect(() => {
    hosts.add(me);
    notify();
    return () => {
      hosts.delete(me);
      notify();
    };
  }, [me]);
  return useSyncExternalStore(subscribe, () => Array.from(hosts).sort((a, b) => a.rank - b.rank)[0] === me);
}

// Actions.

export function toggleReason(number: number, chip: ReasonChip): void {
  const r = state.reasons;
  set({ reasons: r[number] === chip ? omit(r, number) : { ...r, [number]: chip } });
}

export function act(asked: number[], action: IdeaAction, options: { enabled?: boolean; comment?: string } = {}): void {
  // Already on its way, perhaps from another copy: never twice.
  const numbers = asked.filter((n) => !state.busy.has(n));
  if (numbers.length === 0) return;
  const mine = session;
  const at = visit;
  const snapshot = state.ideas;
  // Show the result now; GitHub needs a few seconds. A poll that started earlier is ignored.
  epoch += 1;
  if (action === "reject") decided = markDecided(decided, numbers, Date.now());
  set({
    error: null,
    status: null,
    acted: state.acted + 1,
    busy: toggled(state.busy, numbers, true),
    ideas: state.ideas ? applyOptimistic(state.ideas, numbers, action, options.enabled) : state.ideas,
  });
  const restore = (back: ReadonlySet<number>) => {
    decided = unmarkDecided(decided, [...back]); // the server did not do it: show it again
    if (at !== visit) return refresh(); // the list on screen is newer than the snapshot
    if (!snapshot) return;
    setIdeas((list) => {
      if (!list) return list;
      const cur = new Map(list.map((i) => [i.number, i]));
      return snapshot.flatMap((i) => (back.has(i.number) ? [i] : cur.has(i.number) ? [cur.get(i.number) as Idea] : []));
    });
  };
  const failed = (e: unknown) => {
    if (mine !== session) return;
    setBusy(numbers, false);
    restore(new Set(numbers)); // the server did not do it: put the old state back
    fail(e, at === visit ? [] : numbers);
  };
  // The screen is already right; polling reconciles. Without audit rows there is nothing to undo.
  const done = (text: string, good: number[], ids: (number | undefined)[]) => {
    if (at !== visit) {
      setBusy(numbers.filter((n) => !good.includes(n)), false);
      return landed(good, (list) => applyOptimistic(list, good, action, options.enabled));
    }
    setBusy(numbers, false);
    const known = ids.filter((id): id is number => id !== undefined);
    const whole = known.length === good.length; // an older hub sends none
    set({ last: whole ? text : null, lastRows: whole ? { verb: action, ids: known, numbers: good } : null });
  };
  if (numbers.length === 1 && numbers[0] !== undefined) {
    const n = numbers[0];
    runAction(n, action, options).then((r) => {
      if (mine !== session) return;
      done(`${action} #${n}`, numbers, [r.audit_id]);
    }, failed);
  } else {
    runBulk(numbers, action, options).then((r) => {
      if (mine !== session) return;
      const bad = r.results.filter((x) => !x.ok);
      if (bad.length > 0) {
        setError(bad.map((x) => `#${x.number}: ${x.error ?? "failed"}`).join("; "));
        restore(new Set(bad.map((x) => x.number)));
      }
      // Nothing was done: there is nothing new to name, and naming it would undo something else.
      if (r.succeeded === 0) return setBusy(numbers, false);
      const good = r.results.filter((x) => x.ok);
      done(
        `${action} on ${r.succeeded} ideas`,
        good.map((x) => x.number),
        good.map((x) => x.result?.audit_id),
      );
    }, failed);
  }
}

// Optional one-tap reason (#1492): sent as a `reason:` line with the next approve/reject, then forgotten.
export function decideWithReason(n: number, action: "approve" | "reject"): void {
  if (state.busy.has(n)) return;
  const chip = state.reasons[n];
  set({ reasons: omit(state.reasons, n) });
  act([n], action, chip ? { comment: reasonLine(chip) } : {});
}

/** For an answer nobody may act on any more: it neither succeeds nor fails. */
const never = () => new Promise<never>(() => {});

/** What the list shows once a card decision has been carried out. */
function decidedList(list: Idea[], number: number, action: Decision): Idea[] {
  if (action === "approve") {
    return applyOptimistic(applyOptimistic(list, [number], "approve"), [number], "auto-breakdown", true);
  }
  return applyOptimistic(list, [number], action, action === "park" ? true : undefined);
}

/** A decision from the review card: the screen is already right (the card hides it), the server follows in order. */
export function decide(number: number, action: Decision): Promise<void> {
  if (state.busy.has(number)) return never();
  const mine = session;
  const at = visit;
  const before = state.ideas?.find((i) => i.number === number);
  epoch += 1;
  if (action === "reject") decided = markDecided(decided, [number], Date.now());
  set({ error: null, status: null, busy: toggled(state.busy, [number], true) });
  setIdeas((list) => (list ? decidedList(list, number, action) : list));
  // One at a time: an approve is two audited steps and must stay next to each other, or Undo pops the wrong rows.
  const write: Promise<number[]> = chain.then(() =>
    action === "approve"
      ? approveAndBreakdown(number, partialApproves.get(number))
      : runAction(number, action, action === "park" ? { enabled: true } : {}).then((r) =>
          r.audit_id === undefined ? [] : [r.audit_id],
        ),
  );
  chain = write.catch(() => undefined);
  return write.then(
    (auditIds) => {
      partialApproves.delete(number);
      if (mine !== session) return never();
      if (at !== visit) return landed([number], (list) => decidedList(list, number, action));
      setBusy([number], false);
      set({ lastDecision: { number, action, auditIds } });
    },
    (e: unknown) => {
      const partial = e instanceof AdminError && e.partial;
      if (partial) partialApproves.set(number, e.auditIds); // the retry only needs the breakdown step
      if (mine !== session) return never();
      decided = unmarkDecided(decided, [number]);
      setBusy([number], false);
      // Only this idea goes back to how it was; decisions made since keep their result.
      if (at !== visit) refresh();
      else if (before) {
        setIdeas((list) => {
          if (!list) return list;
          return list.some((i) => i.number === number) ? list.map((i) => (i.number === number ? before : i)) : [...list, before];
        });
      }
      const why = partial ? new Error(`Approved #${number}, but auto-breakdown failed. Press Approve to retry.`) : e;
      throw at === visit ? why : new Error(named([number], message(why)));
    },
  );
}

export function undoCard(): void {
  const last = state.lastDecision;
  if (!last) return;
  const mine = session;
  const at = visit;
  set({ lastDecision: null });
  undoDecision(last.auditIds).then(
    () => {
      if (mine !== session) return;
      decided = unmarkDecided(decided, [last.number]); // only this idea; other rejects stay guarded
      epoch += 1;
      refresh(); // the idea has to come back from the server
    },
    (e: unknown) => {
      if (mine !== session) return;
      epoch += 1;
      refresh(); // something else may have been reversed: show the real state
      fail(e, at === visit ? [] : [last.number]);
    },
  );
}

/** What the review card remembers, kept here so that every copy of it shows the same. */
export function reviewMemory({ handled, lastDecision, failure }: IdeasState): ReviewMemory {
  return {
    handled,
    last: lastDecision,
    failure,
    mark: (n, on) => set({ handled: toggled(state.handled, [n], on) }),
    setLast: () => {}, // `decide` and `undoCard` set it, together with the audit rows
    setFailure: (text) => set({ failure: text }),
    busy: (n) => state.busy.has(n),
  };
}

function nameOf({ verb, numbers }: UndoRows): string {
  return numbers.length === 1 ? `${verb} #${numbers[0]}` : `${verb} on ${numbers.length} ideas`;
}

export function undo(): void {
  const rows = state.lastRows;
  if (state.undoing || !rows) return;
  const mine = session;
  const at = visit;
  const list = state.ideas;
  set({ undoing: true, status: "Undoing…", error: null });
  // Newest first, by name, as the card does it.
  const todo = rows.ids.map((id, i) => ({ id, number: rows.numbers[i] as number })).reverse();
  const undone: Awaited<ReturnType<typeof undoLast>>[] = [];
  const refused: { id: number; number: number; why: string }[] = []; // for good: they are passed over
  const run = async () => {
    for (const row of todo) {
      let r;
      try {
        r = await undoLast(row.id);
      } catch (e) {
        if (!(e instanceof AdminError && e.status === 409)) throw e;
        refused.push({ ...row, why: message(e) });
        continue;
      }
      if (mine !== session) return;
      undone.push(r);
      epoch += 1;
      decided = unmarkDecided(decided, [r.number]);
      if (at === visit && list?.some((i) => i.number === r.number)) {
        const back = (i: Idea): Idea => {
          const next = withLabels(i, r.labels);
          if (r.action !== "edit") return next;
          return { ...next, epic: r.labels.includes("epic"), needs_human: r.labels.includes("needs-human") };
        };
        setIdeas((now) => (now ? now.map((i) => (i.number === r.number ? back(i) : i)) : now));
      } else {
        refresh(); // e.g. an undone reject: the idea has to come back from the server
      }
    }
  };
  const said = () => {
    if (refused.length > 0 && todo.length > 1) {
      const not = refused.map((x) => `#${x.number}`).join(", ");
      return `Undid ${rows.verb} on ${undone.length} of ${todo.length} ideas; not ${not}`;
    }
    const [first] = undone;
    if (!first) return null;
    const what = undone.length === 1 ? `#${first.number}` : `${undone.length} ideas`;
    return `Undid ${first.action} on ${what}${rows.keepsTitle ? " (the new title stays)" : ""}`;
  };
  const finish = (stopped?: unknown) => {
    if (mine !== session) return;
    set({ undoing: false });
    const settled = new Set([...undone.map((r) => r.number), ...refused.map((x) => x.number)]);
    const open = todo.filter((row) => !settled.has(row.number)).reverse();
    const left = { ...rows, ids: open.map((row) => row.id), numbers: open.map((row) => row.number) };
    if (at === visit) {
      // A newer action, taken while this one ran, keeps its name.
      if (state.lastRows === rows && settled.size > 0) {
        set(open.length > 0 ? { last: nameOf(left), lastRows: left } : { last: null, lastRows: null });
      }
      set({ status: said() });
    }
    const about = at === visit ? [] : left.numbers;
    if (stopped instanceof AdminError && (stopped.kind === "rejected-token" || stopped.kind === "missing-token")) {
      return fail(stopped, about);
    }
    const texts = refused.map((x) => (todo.length > 1 || at !== visit ? named([x.number], x.why) : x.why));
    if (stopped !== undefined) texts.push(named(about, message(stopped)));
    if (texts.length > 0) setError(texts.join("; "));
  };
  run().then(() => finish(), finish);
}

/**
 * An edit saved in one of the list's forms; `at` is the visit the form was on. `rows` is null when there
 * is nothing Undo could take back: it restores labels only, and an older hub names no row.
 */
export function edited(at: number, rows: UndoRows | null): void {
  if (at === visit) set({ last: rows ? nameOf(rows) : null, lastRows: rows });
  refresh();
}

/** Oldest first; ideas with no known age keep their place after the dated ones. */
function byAge(a: Idea, b: Idea): number {
  const ta = a.created_at ? Date.parse(a.created_at) : Infinity;
  const tb = b.created_at ? Date.parse(b.created_at) : Infinity;
  return ta === tb ? 0 : ta - tb;
}

export const inboxOf = (ideas: Idea[] | null): Idea[] => (ideas ?? []).filter((i) => i.status === "inbox").sort(byAge);
