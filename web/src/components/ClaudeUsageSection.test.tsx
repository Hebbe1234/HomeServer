import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { sample } from "../api/claudeUsage.test";
import { ClaudeUsageSection } from "./ClaudeUsageSection";

const bucket = (start: string) => ({ ...sample.totals, start, end: start });
const two = {
  ...sample,
  buckets: [
    { ...bucket("2026-11-24T00:00:00+01:00"), total_tokens: 1000 },
    { ...bucket("2026-11-25T00:00:00+01:00"), total_tokens: 2000 },
  ],
};
const drilled = { ...sample, by_model: [{ ...sample.totals, key: "only-sonnet" }] };

function mockFetch() {
  const fn = vi.fn(async (url: string) => {
    const detail = url.includes("from=");
    return { ok: true, status: 200, json: async () => (detail ? drilled : two) };
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}
afterEach(() => vi.unstubAllGlobals());

describe("ClaudeUsageSection", () => {
  it("shows headline numbers with the estimate label and change", async () => {
    mockFetch();
    render(<ClaudeUsageSection />);
    const head = await screen.findByTestId("cu-head-This week");
    expect(head.textContent).toContain("10");
    expect(head.textContent).toContain("$0.50");
    expect(head.textContent).toContain("estimate");
    expect(head.textContent).toContain("▲ 100%");
    expect(head.textContent).toContain("no previous");
  });

  it("refetches when the granularity changes", async () => {
    const fn = mockFetch();
    render(<ClaudeUsageSection />);
    await screen.findByText("opus");
    expect(fn.mock.calls[0]?.[0]).toBe("/claude-usage?granularity=auto");
    fireEvent.click(screen.getByRole("button", { name: "Week" }));
    await waitFor(() => expect(fn.mock.calls.at(-1)?.[0]).toBe("/claude-usage?granularity=week"));
  });

  it("filters the breakdown to a tapped bar and back with Total", async () => {
    const fn = mockFetch();
    render(<ClaudeUsageSection />);
    await screen.findByText("opus");
    fireEvent.click(screen.getAllByRole("button", { name: /tokens, about/ })[1] as HTMLElement);
    await screen.findByText("only-sonnet");
    expect(screen.queryByText("opus")).toBeNull();
    expect(fn.mock.calls.at(-1)?.[0]).toContain("from=");
    fireEvent.click(screen.getByRole("button", { name: "Total" }));
    await screen.findByText("opus");
  });

  it("switches the breakdown tab", async () => {
    mockFetch();
    render(<ClaudeUsageSection />);
    await screen.findByText("opus");
    fireEvent.click(screen.getByRole("tab", { name: "Project" }));
    expect(screen.getByText("HomeServer")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Token kind" }));
    expect(screen.getByText("input")).toBeTruthy();
  });

  it("shows the empty state when the source is not enabled", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 404 }));
    render(<ClaudeUsageSection />);
    expect(await screen.findByText("Claude usage is not enabled")).toBeTruthy();
  });
});
