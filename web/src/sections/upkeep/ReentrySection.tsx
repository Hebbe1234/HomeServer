import type { Reentry, ReentryEntry } from "../../api/reentry";
import { dismissReentry, ReentryCard, reentryDismissed } from "../../components/ReentryCard";
import { formatDayMonth } from "../../format";
import { useReentry } from "../../hooks/useReentry";
import { sectionHref } from "../../route";
import { defineSection, type ViewProps } from "../types";
import { markHandled, useHandled } from "./handled";

/** Above this many lines the "Before you go" card is cut in medium. */
const MEDIUM_LINES = 4;

const keyOf = (r: Reentry) => `reentry:${r.state}:${r.window?.start ?? ""}`;

function beforeEntries(r: Reentry): ReentryEntry[] {
  const b = r.before;
  return b ? [...b.loans, ...b.birthdays, ...b.tasks] : [];
}

function title(r: Reentry): string {
  return r.state === "before" ? "Before you go" : "Welcome back";
}

/** The card's own words for why a line is there. */
const REASON: Record<string, string> = {
  overdue: "overdue",
  due_today: "due today",
  due_soon: "due soon",
  ready: "ready to pick up",
  missed: "missed",
  soon: "coming up",
};

/** "Anna, birthday 31 Dec" before a trip (no reasons yet), "Dune, overdue" after one. */
function miniLine(e: ReentryEntry): string {
  const reason = e.reason ? REASON[e.reason] : null;
  const note = reason ?? (e.day ? `${e.kind === "birthday" ? "" : "due "}${formatDayMonth(e.day)}` : null);
  const parts = [e.kind === "birthday" ? "birthday" : null, note].filter(Boolean).join(" ");
  return parts ? `${e.title}, ${parts}` : e.title;
}

/** What the two named lines leave out. Hidden overdue tasks are not among the lines, so they count apart. */
function leftOut(rest: number, overdue: number, named: number): string | null {
  const parts = [rest > 0 ? `+${rest} more` : null, overdue > 0 ? `${overdue} overdue` : null].filter(Boolean);
  if (parts.length === 0) return null;
  return rest <= 0 && named > 0 ? `+${parts[0]}` : parts.join(", ");
}

/** Whether the card would draw something, leaving dismissal aside. */
function hasCard(r: Reentry): boolean {
  if (!r.window) return false;
  if (r.state === "before") return r.before !== null;
  if (r.state !== "back" || !r.back) return false;
  return r.back.lines.length > 0 || r.back.hidden_overdue > 0;
}

function Mini({ data }: ViewProps<Reentry>) {
  const before = data.state === "before";
  const entries = before ? beforeEntries(data) : (data.back?.lines ?? []);
  // Three lines: two names, then what is left out.
  const more = leftOut(entries.length - 2, before ? 0 : (data.back?.hidden_overdue ?? 0), entries.length);
  return (
    <section className="mini-section" aria-label={title(data)}>
      <h2 className="mini-title">{title(data)}</h2>
      {before && entries.length === 0 && <p className="mini-line">Nothing falls due</p>}
      {entries.slice(0, 2).map((e, i) => (
        <p className="mini-line" key={`${e.title}-${i}`}>
          {miniLine(e)}
        </p>
      ))}
      {more && <p className="mini-line">{more}</p>}
    </section>
  );
}

function Full({ data }: ViewProps<Reentry>) {
  return <ReentryCard reentry={data} onDismiss={() => markHandled(keyOf(data), null)} />;
}

function Medium(props: ViewProps<Reentry>) {
  const { data } = props;
  const entries = data.state === "before" ? beforeEntries(data) : [];
  // "Welcome back" is already capped by the hub.
  if (entries.length <= MEDIUM_LINES) return <Full {...props} />;
  return (
    <section className="reentry" aria-label={title(data)}>
      <h2 className="reentry-title">{title(data)}</h2>
      <ul className="reentry-list">
        {entries.slice(0, MEDIUM_LINES).map((e, i) => (
          <li className="reentry-line" key={`${e.title}-${i}`}>
            {e.title}
          </li>
        ))}
      </ul>
      <p>
        <a href={sectionHref("reentry")}>{entries.length - MEDIUM_LINES} more</a>
      </p>
      <button
        type="button"
        className="reentry-dismiss"
        onClick={() => {
          dismissReentry(data);
          markHandled(keyOf(data), null);
        }}
      >
        Dismiss
      </button>
    </section>
  );
}

export default defineSection<Reentry>({
  use: () => {
    const data = useReentry();
    const handled = useHandled();
    const relevant = !!data && hasCard(data) && !handled.has(keyOf(data)) && !reentryDismissed(data);
    return { data, relevant, urgent: true };
  },
  Mini,
  Medium,
  Full,
});
