import { useCallback, useEffect, useRef, useState } from "react";

import { completeTask } from "../../api/complete";
import type { DayItem, Today } from "../../api/today";
import { DayNav } from "../../components/DayNav";
import { GuestFace } from "../../components/GuestFace";
import { ItemDetails } from "../../components/ItemDetails";
import { Timeline } from "../../components/Timeline";
import { clockTime, isoDate } from "../../format";
import { guestPlan } from "../../sensitivity";
import { useDay, useSectionGuest, useSectionNow, useTodayData } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { cut } from "../text";

const MINI_LINES = 3;
const MINI_MAX = 40;

interface Data {
  day: Today | null; // null while another day loads
  today: Today | null; // the last answer for offset 0, for the mini
  items: DayItem[];
  now: Date;
  offset: number;
  guest: boolean;
  gone: ReadonlySet<string>;
  leaving: ReadonlySet<string>;
  failure: string | null;
  opened: DayItem | null;
  open: (item: DayItem | null) => void;
  complete: (item: DayItem) => void;
  move: (delta: number) => void;
}

function without(set: ReadonlySet<string>, key: string): ReadonlySet<string> {
  const next = new Set(set);
  next.delete(key);
  return next;
}

const keyOf = (item: DayItem) => `${item.kind}-${item.id}`;

/** An undone task whose time has passed; the hub keeps sending it until it is completed. */
const isDue = (item: DayItem, now: Date) =>
  item.kind === "task" && item.group === "timed" && Date.parse(item.start ?? "") <= now.getTime();

/** Without any calendar or task data "nothing planned" would be a claim we cannot back up. */
const hasNoFeed = (day: Today) => !day.sources.gcal?.available && !day.sources.todoist?.available;

/** Still ahead: due tasks, timed things that have not ended, then everything without a time. */
function leftToday(items: DayItem[], now: Date): DayItem[] {
  const t = now.getTime();
  const due = items.filter((i) => isDue(i, now));
  const timed = items.filter((i) => i.group === "timed" && !isDue(i, now) && Date.parse(i.end ?? i.start ?? "") > t);
  const rest = (group: DayItem["group"]) => items.filter((i) => i.group === group);
  return [...due, ...timed, ...rest("all_day"), ...rest("anytime"), ...rest("overdue")];
}

const WHEN = { all_day: "All day", anytime: "Anytime", overdue: "Overdue" };

function miniLine(item: DayItem, now: Date): string {
  const when = item.group === "timed" ? clockTime(item.start) : WHEN[item.group];
  return `${when} ${cut(item.title, MINI_MAX)}${isDue(item, now) ? ", due" : ""}`;
}

/** What to say when there is nothing to list. */
function emptyLine(day: Today | null, offset: number): string {
  if (!day) return offset === 0 ? "Waiting for today's plan" : "Showing another day";
  if (!day.in_window) return "No data for this day";
  return hasNoFeed(day) ? "No calendar or task data" : "Nothing more today";
}

function Mini({ data }: ViewProps<Data>) {
  // A screen left on another day must not show yesterday's plan after midnight.
  const today = data.today?.date === isoDate(data.now) ? data.today : null;
  const all = today?.items.filter((i) => !data.gone.has(keyOf(i))) ?? [];
  // The guest plan goes by the hub's state, which can be a poll old; the clock drops what has ended since.
  const left = leftToday(data.guest ? guestPlan(all) : all, data.now);
  const shown = left.length > MINI_LINES ? left.slice(0, MINI_LINES - 1) : left;
  return (
    <section className="mini-section" aria-label="Day plan">
      <h2 className="mini-title">Day plan</h2>
      {shown.map((item) => (
        <p key={keyOf(item)} className="mini-line">
          {miniLine(item, data.now)}
        </p>
      ))}
      {left.length > shown.length && <p className="mini-line">+{left.length - shown.length} more</p>}
      {left.length === 0 && <p className="mini-line">{emptyLine(today, data.offset)}</p>}
    </section>
  );
}

const typing = (target: EventTarget | null) =>
  target instanceof HTMLElement && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));

function Full({ data }: ViewProps<Data>) {
  const { day, items, now, offset, guest, move, open } = data;
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (typing(event.target)) return;
      if (event.key === "ArrowRight") move(1);
      else if (event.key === "ArrowLeft") move(-1);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [move]);

  const swipe = useRef<{ x: number; y: number } | null>(null);
  const isToday = day?.date === isoDate(now);
  const noFeed = day && hasNoFeed(day);

  return (
    <>
      <section
        className="timeline"
        aria-label="Day plan"
        onPointerDown={(event) => {
          swipe.current = { x: event.clientX, y: event.clientY };
        }}
        onPointerUp={(event) => {
          const start = swipe.current;
          swipe.current = null;
          if (!start) return;
          const dx = event.clientX - start.x;
          const dy = event.clientY - start.y;
          if (Math.abs(dx) >= 60 && Math.abs(dx) > 1.5 * Math.abs(dy)) move(dx < 0 ? 1 : -1);
        }}
        onPointerCancel={() => {
          swipe.current = null;
        }}
      >
        <DayNav offset={offset} onChange={(next) => move(next - offset)} />
        {data.failure && (
          <p className="failure" role="alert">
            {data.failure}
          </p>
        )}
        {guest && day && <GuestFace plan={guestPlan(items)} />}
        {!guest && day && (isToday || items.length > 0) && (
          <Timeline
            items={items}
            now={now}
            showNow={isToday}
            onOpen={open}
            onComplete={data.complete}
            leaving={data.leaving}
            pencilled={(day.pencilled ?? []).filter((block) => !data.gone.has(`task-${block.task_id}`))}
          />
        )}
        {!guest && day && items.length === 0 && !day.in_window && <p className="empty">No data for this day</p>}
        {!guest && day && items.length === 0 && day.in_window && !noFeed && <p className="empty">Nothing planned</p>}
      </section>
      {/* Outside the swipe area: dragging in the dialog must not change the day. */}
      {data.opened && <ItemDetails item={data.opened} onClose={() => open(null)} />}
    </>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const { offset, setOffset } = useDay();
    const { guestOn, wasKnown } = useSectionGuest();
    const { data: day, lastGoodAt, refetch } = useTodayData();
    const [opened, open] = useState<DayItem | null>(null);
    const [leaving, setLeaving] = useState<ReadonlySet<string>>(new Set());
    const [gone, setGone] = useState<ReadonlySet<string>>(new Set()); // completed, until the data agrees
    const [failure, setFailure] = useState<string | null>(null);
    const move = useCallback((delta: number) => setOffset(offset + delta), [offset, setOffset]);
    // Before the first guest answer the day's own guest field may decide; after it, doubt means guest.
    const guest = wasKnown ? guestOn : day?.guest?.active !== false;

    // Adjusting state while rendering, as React recommends, instead of in an effect.
    const [seenOffset, setSeenOffset] = useState(offset);
    if (offset !== seenOffset) {
      setSeenOffset(offset);
      open(null);
      setFailure(null);
    }
    if (guest && opened) open(null);
    // Forget a completed task once a refetch no longer lists it (a recurring one may come back).
    const [seenData, setSeenData] = useState(day);
    if (day !== seenData) {
      setSeenData(day);
      if (day) {
        const present = new Set(day.items.map(keyOf));
        const kept = [...gone].filter((key) => present.has(key));
        if (kept.length !== gone.size) setGone(new Set(kept));
      }
    }
    const [today, setToday] = useState<Today | null>(null);
    if (offset === 0 && day && day !== today) setToday(day);

    const complete = (item: DayItem) => {
      const key = keyOf(item);
      setFailure(null);
      setLeaving((old) => new Set(old).add(key));
      completeTask(item.id).then(
        () => {
          setGone((old) => new Set(old).add(key));
          setLeaving((old) => without(old, key));
          refetch();
        },
        () => {
          setLeaving((old) => without(old, key));
          setFailure(`Could not complete “${item.title}”. Try again.`);
        },
      );
    };

    const items = day ? day.items.filter((item) => !gone.has(keyOf(item))) : [];
    // Once any day has arrived the frame stays, so the navigation does not vanish while a day loads.
    const data =
      day || lastGoodAt
        ? { day, today, items, now, offset, guest, gone, leaving, failure, opened, open, complete, move }
        : null;
    return { data, relevant: data !== null };
  },
  Mini,
  Medium: Full,
  Full,
});
