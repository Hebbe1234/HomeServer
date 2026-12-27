import type { DayItem, ItemState, PencilledBlock } from "../api/today";
import {
  clockTime,
  formatClock,
  formatDate,
  formatDayMonth,
  isoDate,
} from "../format";

interface Props {
  /** In the order the hub gives them; this component never re-sorts. */
  items: DayItem[];
  now: Date;
  /** The now marker belongs on today only. */
  showNow: boolean;
  /** Tap on a row: show its details. */
  onOpen?: (item: DayItem) => void;
  /** Tap on a task's circle: complete it. Events have no such button. */
  onComplete?: (item: DayItem) => void;
  /** Keys (`kind-id`) of tasks being completed right now: they fade out at once. */
  leaving?: ReadonlySet<string>;
  /** Suggested blocks for tasks (read-only): one dim line each, nothing when empty. */
  pencilled?: PencilledBlock[];
}

type Node =
  | { type: "label"; key: string; text: string }
  | { type: "item"; key: string; item: DayItem }
  | { type: "now"; key: string }
  | { type: "pencilled"; key: string; block: PencilledBlock };

function startMs(item: DayItem): number | null {
  if (!item.start || item.start.length <= 10) return null; // a plain date has no time of day
  const ms = Date.parse(item.start);
  return Number.isNaN(ms) ? null : ms;
}

/** ended / current / upcoming from the clock, so it stays right between two fetches. */
function stateOf(item: DayItem, now: Date): ItemState | null {
  if (item.group !== "timed") return null;
  const start = startMs(item);
  if (start === null) return item.state;
  const end = item.end ? Date.parse(item.end) : Number.NaN;
  const t = now.getTime();
  if (item.kind === "event" && end > start)
    return t >= end ? "ended" : t >= start ? "current" : "upcoming";
  return t >= start ? "ended" : "upcoming";
}

function build(items: DayItem[], now: Date, showNow: boolean): Node[] {
  const nodes: Node[] = [];
  let last: DayItem["group"] | null = null;
  const labels: Partial<Record<DayItem["group"], string>> = {
    overdue: "Overdue",
    all_day: "All day",
    anytime: "Anytime",
  };
  for (const item of items) {
    if (item.group !== last) {
      const text = labels[item.group];
      if (text) nodes.push({ type: "label", key: `label-${item.group}`, text });
      last = item.group;
    }
    nodes.push({ type: "item", key: `${item.kind}-${item.id}`, item });
  }

  if (showNow) {
    const timed = nodes
      .map((node, index) => ({ node, index }))
      .filter(
        (entry) =>
          entry.node.type === "item" && entry.node.item.group === "timed",
      );
    let insertAt: number;
    if (timed.length > 0) {
      const t = now.getTime();
      insertAt = timed[0]!.index; // before the first timed item unless something has started
      for (const { node, index } of timed) {
        if (node.type !== "item") continue;
        const start = startMs(node.item);
        if (start !== null && start <= t) insertAt = index + 1;
      }
    } else {
      // No timed items: after overdue and all-day, before the tasks without a time.
      const anytime = nodes.findIndex(
        (node) =>
          (node.type === "label" && node.key === "label-anytime") ||
          (node.type === "item" && node.item.group === "anytime"),
      );
      insertAt = anytime === -1 ? nodes.length : anytime;
    }
    nodes.splice(insertAt, 0, { type: "now", key: "now" });
  }
  return nodes;
}

/** Put each pencilled block before the first timed item that starts later, else after the last. */
function withPencilled(nodes: Node[], blocks: PencilledBlock[]): Node[] {
  const out = [...nodes];
  for (const block of [...blocks].sort((a, b) => a.start.localeCompare(b.start))) {
    const at = Date.parse(block.start);
    let insertAt = -1;
    let lastTimed = -1;
    out.forEach((node, index) => {
      if (node.type !== "item" || node.item.group !== "timed") return;
      lastTimed = index;
      const start = startMs(node.item);
      if (insertAt === -1 && start !== null && start > at) insertAt = index;
    });
    if (insertAt === -1) {
      insertAt =
        lastTimed !== -1
          ? lastTimed + 1
          : (() => {
              const anytime = out.findIndex(
                (node) =>
                  (node.type === "label" && node.key === "label-anytime") ||
                  (node.type === "item" && node.item.group === "anytime"),
              );
              return anytime === -1 ? out.length : anytime;
            })();
    }
    out.splice(insertAt, 0, {
      type: "pencilled",
      key: `pencilled-${block.task_id}-${block.start}`,
      block,
    });
  }
  return out;
}

/** "Mon 23 Nov · 19:42": the marker only shows on today, so the viewer's date is the day. */
function nowLabel(now: Date): string {
  const today = isoDate(now);
  const weekday = formatDate(today).weekdayShort;
  return `${weekday} ${formatDayMonth(today)} · ${formatClock(now)}`;
}

function whenText(item: DayItem): string {
  if (item.group === "overdue") return formatDayMonth(item.start ?? "");
  if (item.group !== "timed") return "";
  const start = clockTime(item.start);
  const end = clockTime(item.end);
  return item.kind === "event" && end && end !== start
    ? `${start}–${end}`
    : start;
}

function Priority({ priority }: { priority: number | null }) {
  if (priority === 4)
    return (
      <span className="tl-prio tl-prio-4" aria-label="Urgent">
        !!
      </span>
    );
  if (priority === 3)
    return (
      <span className="tl-prio tl-prio-3" aria-label="High priority">
        !
      </span>
    );
  return null;
}

function HubMark({ item }: { item: DayItem }) {
  if (item.kind !== "task" || !item.hub) return null;
  return (
    <span className="tl-hub" aria-label="Made by the hub" title="Made by the hub">
      ⚙
    </span>
  );
}

function HomeworkMark({ item }: { item: DayItem }) {
  if (item.kind !== "task" || !item.homework_ready) return null;
  return (
    <a
      className="tl-homework"
      href={`https://todoist.com/showTask?id=${encodeURIComponent(item.id)}`}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`Homework ready: ${item.title}`}
    >
      lektie klar
    </a>
  );
}

export function Timeline({
  items,
  now,
  showNow,
  onOpen,
  onComplete,
  leaving,
  pencilled,
}: Props) {
  return (
    <ol className="tl">
      {withPencilled(build(items, now, showNow), pencilled ?? []).map((node) => {
        if (node.type === "pencilled") {
          const { block } = node;
          return (
            <li
              key={node.key}
              className="tl-pencilled"
              data-kind="pencilled"
              data-title={block.title}
            >
              <span className="tl-when">
                {clockTime(block.start)}–{clockTime(block.end)}
              </span>
              <span className="tl-title">Pencilled: {block.title}</span>
            </li>
          );
        }
        if (node.type === "label") {
          return (
            <li key={node.key} className="tl-label" data-kind="label">
              {node.text}
            </li>
          );
        }
        if (node.type === "now") {
          return (
            <li key={node.key} className="tl-now" data-kind="now">
              {nowLabel(now)}
            </li>
          );
        }
        const { item } = node;
        const state = stateOf(item, now);
        return (
          <li
            key={node.key}
            className="tl-item"
            data-kind={item.kind}
            data-group={item.group}
            data-title={item.title}
            {...(state ? { "data-state": state } : {})}
            {...(leaving?.has(node.key) ? { "data-leaving": "true" } : {})}
          >
            {item.kind === "task" && onComplete && (
              <button
                type="button"
                className="tl-check"
                aria-label={`Complete ${item.title}`}
                onClick={() => onComplete(item)}
              />
            )}
            {onOpen ? (
              <button
                type="button"
                className="tl-open"
                aria-label={`Details: ${item.title}`}
                onClick={() => onOpen(item)}
              >
                <span className="tl-when">{whenText(item)}</span>
                <span className="tl-title">{item.title}</span>
                {item.kind === "task" && <Priority priority={item.priority} />}
                <HubMark item={item} />
              </button>
            ) : (
              <div className="tl-open">
                <span className="tl-when">{whenText(item)}</span>
                <span className="tl-title">{item.title}</span>
                {item.kind === "task" && <Priority priority={item.priority} />}
                <HubMark item={item} />
              </div>
            )}
            <HomeworkMark item={item} />
          </li>
        );
      })}
    </ol>
  );
}
