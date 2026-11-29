import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Graveyard } from "../api/graveyard";
import { GraveyardCard } from "./GraveyardCard";

afterEach(() => vi.unstubAllGlobals());

const DATA: Graveyard = {
  tasks: [
    { id: "1", content: "Fix bike", postponements: 4, labels: ["home"] },
    { id: "2", content: "Call bank", postponements: 3, labels: [] },
  ],
  by_label: [{ key: "home", rate: 2.5 }],
};

function stubFetch(status = 200) {
  const mock = vi.fn(async () => new Response("{}", { status }));
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("GraveyardCard", () => {
  it("is hidden when nothing is stuck or the data is missing", () => {
    const { container, rerender } = render(<GraveyardCard graveyard={null} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<GraveyardCard graveyard={{ tasks: [], by_label: [] }} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("opens to show the tasks, the hint and the worst label", async () => {
    render(<GraveyardCard graveyard={DATA} />);
    const toggle = screen.getByRole("button", { name: /keep postponing/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(toggle);
    expect(screen.getByText(/Fix bike/)).toBeVisible();
    expect(screen.getByText(/Shrink it/)).toBeVisible();
    expect(screen.getByText(/Most rescheduled label: home/)).toBeVisible();
  });

  it("buries a task and removes it from the list", async () => {
    const mock = stubFetch();
    render(<GraveyardCard graveyard={DATA} />);
    await userEvent.click(
      screen.getByRole("button", { name: /keep postponing/i }),
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Bury Fix bike" }),
    );
    await waitFor(() => expect(screen.queryByText(/Fix bike/)).toBeNull());
    expect(mock).toHaveBeenCalledWith(
      "/tasks/1/bury",
      expect.objectContaining({ method: "POST" }),
    );
    expect(screen.getByText(/Call bank/)).toBeVisible();
  });

  it("completes a task through the complete endpoint", async () => {
    const mock = stubFetch();
    render(<GraveyardCard graveyard={DATA} />);
    await userEvent.click(
      screen.getByRole("button", { name: /keep postponing/i }),
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Complete Call bank" }),
    );
    await waitFor(() => expect(screen.queryByText(/Call bank/)).toBeNull());
    expect(mock).toHaveBeenCalledWith("/tasks/2/complete", expect.anything());
  });

  it("keeps the task and tells the user when the hub fails", async () => {
    stubFetch(502);
    render(<GraveyardCard graveyard={DATA} />);
    await userEvent.click(
      screen.getByRole("button", { name: /keep postponing/i }),
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Bury Fix bike" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Could not update/,
    );
    expect(screen.getByRole("button", { name: "Bury Fix bike" })).toBeVisible();
  });

  it("disappears once the last task is handled", async () => {
    stubFetch();
    const one: Graveyard = { tasks: [DATA.tasks[0]!], by_label: [] };
    const { container } = render(<GraveyardCard graveyard={one} />);
    await userEvent.click(
      screen.getByRole("button", { name: /keep postponing/i }),
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Bury Fix bike" }),
    );
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });
});
