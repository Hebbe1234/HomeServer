import { useId } from "react";

import type { GroceryItem } from "../../api/meals";
import { MEALS_HREF } from "../../route";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { usePush, useWeek, type Push } from "./useMeals";

const MEDIUM_ITEMS = 8;

interface Data {
  items: GroceryItem[];
  push: Push;
  send: () => void;
}

function resultText(push: Push): string | null {
  if (push.state === "failed") return "Could not send to Todoist. Try again.";
  if (push.state !== "done") return null;
  const sent = push.created === 0 ? "Already in Todoist" : `Sent ${push.created} to Todoist`;
  return sent + (push.created > 0 && push.skipped > 0 ? `, ${push.skipped} were already there` : "");
}

function List({ data, limit }: { data: Data; limit?: number }) {
  const heading = useId();
  const { items, push, send } = data;
  const more = limit === undefined ? 0 : items.length - limit;
  const result = resultText(push);
  return (
    <section className="meals-grocery" aria-labelledby={heading}>
      <h2 className="meals-grocery-heading" id={heading}>
        Grocery list
      </h2>
      <ul className="meals-grocery-list">
        {items.slice(0, limit).map((g) => (
          <li key={g.text}>{g.text}</li>
        ))}
      </ul>
      {more > 0 && (
        <p>
          <a href={MEALS_HREF}>+{more} more</a>
        </p>
      )}
      <button type="button" className="meals-send" onClick={send} disabled={push.state === "sending"}>
        {push.state === "sending" ? "Sending…" : "Send to Todoist"}
      </button>
      {result && (
        <p className="meals-result" role={push.state === "failed" ? "alert" : "status"}>
          {result}
        </p>
      )}
    </section>
  );
}

function Mini({ data }: ViewProps<Data>) {
  const { items, push } = data;
  const status = push.state === "sending" ? "Sending…" : resultText(push);
  return (
    <section className="mini-section" aria-label="Grocery list">
      <h2 className="mini-title">Grocery list</h2>
      <p className="mini-line">
        {items.length} {items.length === 1 ? "item" : "items"} to buy
      </p>
      <p className="mini-line">{cut(items.map((i) => i.text).join(", "), 48)}</p>
      {status && <p className="mini-line">{status}</p>}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const week = useWeek();
    const { push, send } = usePush(week?.week ?? "");
    return {
      data: week && { items: week.grocery, push, send },
      relevant: !!week && week.plan.length > 0 && week.grocery.length > 0,
    };
  },
  Mini,
  Medium: ({ data }) => <List data={data} limit={MEDIUM_ITEMS} />,
  Full: ({ data }) => <List data={data} />,
});
