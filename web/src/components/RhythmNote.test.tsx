import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { OverdueRhythm } from "../api/rhythms";
import { RhythmNote } from "./RhythmNote";

const NOW = new Date(2026, 10, 29, 12, 0);
const HAIRCUT: OverdueRhythm = {
  title: "Haircut",
  key: "haircut",
  typical_days: 42,
  last_seen: "2026-10-04",
  overdue_ratio: 1.43,
};

afterEach(() => vi.unstubAllGlobals());

describe("RhythmNote", () => {
  it("shows nothing without rhythms", () => {
    const { container } = render(<RhythmNote rhythms={[]} now={NOW} />);
    expect(container).toBeEmptyDOMElement();
    const { container: c2 } = render(<RhythmNote rhythms={null} now={NOW} />);
    expect(c2).toBeEmptyDOMElement();
  });

  it("shows the most overdue rhythm as a line", () => {
    render(<RhythmNote rhythms={[HAIRCUT]} now={NOW} />);
    expect(screen.getByText("Haircut: usually every 6 weeks, last 8 weeks ago")).toBeInTheDocument();
  });

  it("mutes through the hub and then shows the next rhythm or nothing", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    const next = { ...HAIRCUT, title: "Dentist", key: "dentist", typical_days: 180, last_seen: "2026-01-01" };
    render(<RhythmNote rhythms={[HAIRCUT, next]} now={NOW} />);
    await userEvent.click(screen.getByRole("button", { name: "Mute" }));
    expect(fetchMock).toHaveBeenCalledWith("/rhythms/haircut/mute", expect.objectContaining({ method: "POST" }));
    expect(await screen.findByText(/Dentist: usually every 26 weeks/)).toBeInTheDocument();
    expect(screen.queryByText(/Haircut/)).not.toBeInTheDocument();
  });

  it("keeps the line and says so when muting fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 500 })));
    render(<RhythmNote rhythms={[HAIRCUT]} now={NOW} />);
    await userEvent.click(screen.getByRole("button", { name: "Mute" }));
    expect(await screen.findByText(/Could not mute/)).toBeInTheDocument();
    expect(screen.getByText(/Haircut: usually/)).toBeInTheDocument();
  });
});
