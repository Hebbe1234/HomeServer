import { useEffect } from "react";

import { dossierLines } from "../api/dossier";
import type { DayItem } from "../api/today";
import { formatDayMonth } from "../format";
import { useDossier } from "../hooks/useDossier";
import { PersonLink } from "./PersonLink";
import { ReadLocally } from "./ReadLocally";

const GROUPS: Record<DayItem["group"], string> = {
  overdue: "Overdue",
  all_day: "All day",
  timed: "At a set time",
  anytime: "Anytime",
};

function clock(iso: string | null): string {
  const match = iso ? /T(\d{2}:\d{2})/.exec(iso) : null;
  return match?.[1] ?? "";
}

function when(item: DayItem): string {
  const day = formatDayMonth(item.start ?? "");
  const start = clock(item.start);
  const end = clock(item.end);
  const time = start && end && end !== start ? `${start}–${end}` : start;
  return [day, time].filter(Boolean).join(" · ");
}

function priorityText(priority: number | null): string | null {
  if (priority === 4) return "Urgent";
  if (priority === 3) return "High priority";
  return null;
}

interface Props {
  item: DayItem;
  onClose: () => void;
}

export function ItemDetails({ item, onClose }: Props) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const dossier = useDossier(item.kind === "event" ? item.id : null);
  const lines = dossier ? dossierLines(dossier) : [];
  const priority = item.kind === "task" ? priorityText(item.priority) : null;
  return (
    <div className="details-backdrop" onClick={onClose}>
      <div
        className="details"
        role="dialog"
        aria-modal="true"
        aria-label={item.title}
        onClick={(event) => event.stopPropagation()}
      >
        <h2>{item.title}</h2>
        <dl>
          <dt>Type</dt>
          <dd>{item.kind === "task" ? "Task" : "Event"}</dd>
          <dt>When</dt>
          <dd>
            {[GROUPS[item.group], when(item)].filter(Boolean).join(" · ")}
          </dd>
          {priority && (
            <>
              <dt>Priority</dt>
              <dd>{priority}</dd>
            </>
          )}
        </dl>
        {lines.length > 0 && (
          <section className="dossier">
            <h3>What the hub knows</h3>
            <ul>
              {lines.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </section>
        )}
        {dossier?.birthday && (
          <p className="details-person">
            <PersonLink name={dossier.birthday.name} />
          </p>
        )}
        <ReadLocally url={dossier?.ark_url} />
        <button type="button" onClick={onClose} autoFocus>
          Close
        </button>
      </div>
    </div>
  );
}
