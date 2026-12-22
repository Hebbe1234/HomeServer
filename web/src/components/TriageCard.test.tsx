import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TriageShortcuts, TriageTask } from "../api/triage";
import { TriageCard } from "./TriageCard";
import { TriageLink } from "./TriageLink";

afterEach(() => vi.unstubAllGlobals());

const TASKS: TriageTask[] = [
  { id: "1", content: "Fix bike", due: "2026-11-20", priority: 1, labels: [], suggested: "2026-12-03", postponements: 0 },
  { id: "2", content: "Call bank", due: "2026-11-25", priority: 1, labels: [], suggested: "2026-12-04", postponements: 0 },
];
const SHORTCUTS: TriageShortcuts = { tomorrow: "2026-12-02", weekend: "2026-12-05", next_week: "2026-12-07" };

function stubFetch(status = 200) {
  const mock = vi.fn(async () => new Response("{}", { status }));
  vi.stubGlobal("fetch", mock);
  return mock;
}

const card = () => render(<TriageCard tasks={TASKS} shortcuts={SHORTCUTS} />);

describe("TriageCard", () => {
  it("shows the first task, its suggested day and the shortcuts", () => {
    card();
    expect(screen.getByText("Fix bike")).toBeVisible();
    expect(screen.getByRole("button", { name: /suggested/ })).toBeVisible();
    for (const name of ["Tomorrow", "Weekend", "Next week", "Bury", "Done"]) {
      expect(screen.getByRole("button", { name })).toBeVisible();
    }
  });

  it.each([
    ["Tomorrow", "2026-12-02"],
    ["Weekend", "2026-12-05"],
    ["Next week", "2026-12-07"],
  ])("%s reschedules and advances", async (name, due) => {
    const mock = stubFetch();
    card();
    await userEvent.click(screen.getByRole("button", { name }));
    expect(mock).toHaveBeenCalledWith(
      "/tasks/1/reschedule",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ due }) }),
    );
    expect(screen.getByText("Call bank")).toBeVisible();
  });

  it("the suggested button uses the suggested day", async () => {
    const mock = stubFetch();
    card();
    await userEvent.click(screen.getByRole("button", { name: /suggested/ }));
    expect(mock).toHaveBeenCalledWith(
      "/tasks/1/reschedule",
      expect.objectContaining({ body: JSON.stringify({ due: "2026-12-03" }) }),
    );
  });

  it("bury and done pass source=triage and offer no undo", async () => {
    const mock = stubFetch();
    card();
    await userEvent.click(screen.getByRole("button", { name: "Bury" }));
    expect(mock).toHaveBeenCalledWith("/tasks/1/bury?source=triage", expect.objectContaining({ method: "POST" }));
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(mock).toHaveBeenCalledWith("/tasks/2/complete?source=triage", expect.objectContaining({ method: "POST" }));
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("undo reschedules back to the old date and brings the card back", async () => {
    const mock = stubFetch();
    card();
    await userEvent.click(screen.getByRole("button", { name: "Tomorrow" }));
    await userEvent.click(await screen.findByRole("button", { name: "Undo" }));
    expect(mock).toHaveBeenLastCalledWith(
      "/tasks/1/reschedule",
      expect.objectContaining({ body: JSON.stringify({ due: "2026-11-20" }) }),
    );
    expect(screen.getByText("Fix bike")).toBeVisible();
  });

  it("keeps the card with an error and retries after a failed write", async () => {
    const mock = stubFetch(502);
    card();
    await userEvent.click(screen.getByRole("button", { name: "Tomorrow" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Fix bike/);
    expect(screen.getByRole("heading", { name: "Fix bike" })).toBeVisible();
    mock.mockImplementation(async () => new Response("{}", { status: 200 }));
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(screen.getByText("Call bank")).toBeVisible();
  });

  it("renders nothing for an empty list", () => {
    const { container } = render(<TriageCard tasks={[]} shortcuts={SHORTCUTS} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("TriageLink", () => {
  it("shows the count and hides at zero", () => {
    const base = { shortcuts: SHORTCUTS, stale: false, triggerTime: "16:30", tomorrowFirst: null };
    const { container, rerender } = render(<TriageLink triage={{ ...base, tasks: TASKS }} />);
    expect(screen.getByRole("link", { name: "Triage (2)" })).toHaveAttribute("href", "#/triage");
    rerender(<TriageLink triage={{ ...base, tasks: [] }} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<TriageLink triage={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("TriageCard shut-down state", () => {
  const finish = async (tomorrowFirst: { summary: string; start: string } | null) => {
    stubFetch();
    render(<TriageCard tasks={TASKS} shortcuts={SHORTCUTS} tomorrowFirst={tomorrowFirst} />);
    await userEvent.click(screen.getByRole("button", { name: "Bury" }));
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
  };

  it("says Shut down with tomorrow's first fixed item", async () => {
    await finish({ summary: "Dentist", start: "08:15" });
    expect(screen.getByRole("heading", { name: "Shut down" })).toBeVisible();
    expect(screen.getByText("Tomorrow starts with Dentist at 08:15.")).toBeVisible();
  });

  it("says nothing fixed tomorrow when there is no timed event", async () => {
    await finish(null);
    expect(screen.getByRole("heading", { name: "Shut down" })).toBeVisible();
    expect(screen.getByText("Nothing fixed tomorrow.")).toBeVisible();
  });

  it("is not shown while a task remains", () => {
    card();
    expect(screen.queryByText("Shut down")).toBeNull();
  });
});
