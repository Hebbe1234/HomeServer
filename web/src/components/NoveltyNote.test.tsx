import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Novelty } from "../api/novelty";
import { NoveltyNote } from "./NoveltyNote";

const NOTE = "Novelty has been low for 3 weeks. Novelty index 0.05 (1 is all new)";
const base: Novelty = {
  status: "ok",
  index: 0.05,
  line: "Novelty index 0.05 (1 is all new)",
  low_weeks: 3,
  note: NOTE,
  nudge: { title: "Soon Concert", venue: "Nordkraft", start: "2026-12-06T20:00:00+01:00", url: null },
};

describe("NoveltyNote", () => {
  it("shows the note and the one nudge", () => {
    render(<NoveltyNote novelty={base} />);
    expect(screen.getByText(NOTE)).toBeInTheDocument();
    expect(screen.getByText(/Something new: Soon Concert at Nordkraft/)).toBeInTheDocument();
  });

  it("links the nudge when it has a url", () => {
    render(<NoveltyNote novelty={{ ...base, nudge: { ...base.nudge!, url: "https://v.example/1" } }} />);
    expect(screen.getByRole("link", { name: "Soon Concert" })).toHaveAttribute("href", "https://v.example/1");
  });

  it("shows only the note when there is no nudge", () => {
    render(<NoveltyNote novelty={{ ...base, nudge: null }} />);
    expect(screen.getByText(NOTE)).toBeInTheDocument();
    expect(screen.queryByText(/Something new/)).toBeNull();
  });

  it("is absent before three low weeks", () => {
    const { container } = render(
      <NoveltyNote novelty={{ ...base, low_weeks: 2, note: null, nudge: null }} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("is absent when the data is stale or missing", () => {
    const { container } = render(<NoveltyNote novelty={{ ...base, status: "stale", note: null }} />);
    expect(container).toBeEmptyDOMElement();
    const none = render(<NoveltyNote novelty={null} />);
    expect(none.container).toBeEmptyDOMElement();
  });
});
