import { useEffect, useRef, useState } from "react";

// Types mirror the hub's GET /claude-usage (src/homeserver/api/claude_usage.py).
// Every cost is an ESTIMATE from a price table, never what was billed.

export type Granularity = "auto" | "hour" | "day" | "week" | "month";
export const GRANULARITIES: Granularity[] = ["auto", "hour", "day", "week", "month"];

export interface UsageTotals {
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  cost_estimated: boolean;
}
export interface UsageBucket extends UsageTotals {
  start: string;
  end: string;
}
export interface UsageBreakdown extends UsageTotals {
  key: string;
}
export interface UsageKind {
  kind: string;
  tokens: number;
  estimated_cost_usd: number;
}
export interface UsageHeadline {
  period_start: string;
  tokens: number;
  estimated_cost_usd: number;
  previous_tokens: number;
  previous_estimated_cost_usd: number;
  change_tokens_pct: number | null;
  change_cost_pct: number | null;
}
export interface ClaudeUsage {
  granularity: string;
  start: string;
  end: string;
  buckets: UsageBucket[];
  totals: UsageTotals;
  by_model: UsageBreakdown[];
  by_project: UsageBreakdown[];
  by_token_kind: UsageKind[];
  headlines: {
    this_hour: UsageHeadline;
    this_week: UsageHeadline;
    this_month: UsageHeadline;
  };
}

/** Thrown when the hub has no Claude usage source switched on. */
export class UsageNotEnabled extends Error {}

const TIMEOUT_MS = 15_000;

type Rec = Record<string, unknown>;
const rec = (v: unknown): v is Rec => typeof v === "object" && v !== null;
const num = (v: unknown) => typeof v === "number";
const str = (v: unknown) => typeof v === "string";
const numOrNull = (v: unknown) => v === null || typeof v === "number";
const listOf = (v: unknown, ok: (x: unknown) => boolean) => Array.isArray(v) && v.every(ok);

function isTotals(v: unknown): v is UsageTotals {
  return (
    rec(v) &&
    num(v.input_tokens) &&
    num(v.output_tokens) &&
    num(v.cache_read_tokens) &&
    num(v.cache_write_tokens) &&
    num(v.total_tokens) &&
    num(v.estimated_cost_usd) &&
    typeof v.cost_estimated === "boolean"
  );
}
const isBucket = (v: unknown) => isTotals(v) && str((v as unknown as Rec).start) && str((v as unknown as Rec).end);
const isBreakdown = (v: unknown) => isTotals(v) && str((v as unknown as Rec).key);
const isKind = (v: unknown) =>
  rec(v) && str(v.kind) && num(v.tokens) && num(v.estimated_cost_usd);
const isHeadline = (v: unknown) =>
  rec(v) &&
  str(v.period_start) &&
  num(v.tokens) &&
  num(v.estimated_cost_usd) &&
  num(v.previous_tokens) &&
  num(v.previous_estimated_cost_usd) &&
  numOrNull(v.change_tokens_pct) &&
  numOrNull(v.change_cost_pct);

/** Tolerant guard: extra fields are fine, missing or mistyped ones are not. */
export function isClaudeUsage(value: unknown): value is ClaudeUsage {
  if (!rec(value)) return false;
  const h = value.headlines;
  return (
    str(value.granularity) &&
    str(value.start) &&
    str(value.end) &&
    listOf(value.buckets, isBucket) &&
    isTotals(value.totals) &&
    listOf(value.by_model, isBreakdown) &&
    listOf(value.by_project, isBreakdown) &&
    listOf(value.by_token_kind, isKind) &&
    rec(h) &&
    isHeadline(h.this_hour) &&
    isHeadline(h.this_week) &&
    isHeadline(h.this_month)
  );
}

export interface UsageQuery {
  granularity: Granularity;
  from?: string;
  to?: string;
}

/** Load usage for one granularity and optional window. Rejects with UsageNotEnabled on 404/503. */
export async function fetchClaudeUsage(q: UsageQuery, signal?: AbortSignal): Promise<ClaudeUsage> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const params = new URLSearchParams({ granularity: q.granularity });
  if (q.from) params.set("from", q.from);
  if (q.to) params.set("to", q.to);
  const response = await fetch(`/claude-usage?${params.toString()}`, { signal: combined });
  if (response.status === 404 || response.status === 503) throw new UsageNotEnabled();
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isClaudeUsage(body)) throw new Error("the hub's answer is not Claude usage");
  return body;
}

export interface UsageState {
  data: ClaudeUsage | null;
  loading: boolean;
  failed: boolean;
  notEnabled: boolean;
}

interface Settled {
  key: string;
  data: ClaudeUsage | null;
  failed: boolean;
  notEnabled: boolean;
}

/**
 * Fetch on every change of the query; keeps the previous data while loading (no layout shift).
 * With `seed` (data the caller already holds) the default view takes it and asks nothing. The seed also
 * counts as the settled data for the default period, so leaving it keeps the chart up while the new period loads.
 */
export function useClaudeUsage(q: UsageQuery, seed?: ClaudeUsage | null): UsageState {
  const [settled, setSettled] = useState<Settled | null>(null);
  const { granularity, from, to } = q;
  const key = `${granularity}|${from ?? ""}|${to ?? ""}`;
  const seeded = seed !== undefined && granularity === "auto" && !from && !to;
  // A ref: the caller polls the seed, and a new one must not ask for the period again.
  const latestSeed = useRef(seed);
  useEffect(() => {
    latestSeed.current = seed;
  }, [seed]);
  useEffect(() => {
    if (seeded) return;
    const ctl = new AbortController();
    fetchClaudeUsage({ granularity, from, to }, ctl.signal)
      .then((data) => setSettled({ key, data, failed: false, notEnabled: false }))
      .catch((e: unknown) => {
        if (ctl.signal.aborted) return;
        const off = e instanceof UsageNotEnabled;
        setSettled((s) => ({ key, data: s?.data ?? latestSeed.current ?? null, failed: !off, notEnabled: off }));
      });
    return () => ctl.abort();
  }, [key, granularity, from, to, seeded]);
  if (seeded) return { data: seed ?? null, loading: seed === null, failed: false, notEnabled: false };
  const held: Settled | null =
    settled ?? (seed !== undefined ? { key: "auto||", data: seed, failed: false, notEnabled: false } : null);
  return {
    data: held?.data ?? null,
    loading: held?.key !== key,
    failed: held?.failed ?? false,
    notEnabled: held?.notEnabled ?? false,
  };
}
