import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ShelfTrim, TrimCandidate } from "../api/shelfTrim";
import { ShelfTrimCard } from "./ShelfTrimCard";

const cand = (key: string, gb: number): TrimCandidate => ({
  key,
  title: `Title ${key}`,
  service: "radarr",
  size_gb: gb,
  score: 20,
  reason: "never played",
});

const trim = (...c: TrimCandidate[]): ShelfTrim => ({
  candidates: c,
  freed_gb: 0,
  as_of: "2026-12-11T12:00:00Z",
  stale: false,
});

describe("ShelfTrimCard", () => {
  it("is hidden without candidates", () => {
    expect(render(<ShelfTrimCard trim={null} onDecide={vi.fn()} />).container).toBeEmptyDOMElement();
    expect(render(<ShelfTrimCard trim={trim()} onDecide={vi.fn()} />).container).toBeEmptyDOMElement();
  });

  it("lists the titles with the GB total", () => {
    render(<ShelfTrimCard trim={trim(cand("a", 40), cand("b", 12.5))} onDecide={vi.fn()} />);
    expect(screen.getByText("Title a")).toBeInTheDocument();
    expect(screen.getByText("52.5 GB could be freed")).toBeInTheDocument();
  });

  it("Keep decides without confirm and the row goes away", async () => {
    const onDecide = vi.fn(async () => {});
    render(<ShelfTrimCard trim={trim(cand("a", 40), cand("b", 5))} onDecide={onDecide} />);
    await userEvent.click(screen.getAllByRole("button", { name: "Keep" })[0]!);
    expect(onDecide).toHaveBeenCalledWith("a", "keep", false);
    expect(screen.queryByText("Title a")).toBeNull();
    expect(screen.getByText("Title b")).toBeInTheDocument();
  });

  it("Remind snoozes", async () => {
    const onDecide = vi.fn(async () => {});
    render(<ShelfTrimCard trim={trim(cand("a", 40))} onDecide={onDecide} />);
    await userEvent.click(screen.getByRole("button", { name: "Remind" }));
    expect(onDecide).toHaveBeenCalledWith("a", "remind", false);
  });

  it("Remove asks first and only the confirmation removes", async () => {
    const onDecide = vi.fn(async () => {});
    render(<ShelfTrimCard trim={trim(cand("a", 40))} onDecide={onDecide} />);
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(onDecide).not.toHaveBeenCalled();
    expect(screen.getByRole("alertdialog")).toHaveTextContent("Remove Title a and delete its files (40.0 GB)?");
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onDecide).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, remove" }));
    expect(onDecide).toHaveBeenCalledWith("a", "remove", true);
    expect(screen.queryByText("Title a")).toBeNull();
  });

  it("keeps the row and says so when the decision fails", async () => {
    const onDecide = vi.fn(async () => {
      throw new Error("nope");
    });
    render(<ShelfTrimCard trim={trim(cand("a", 40))} onDecide={onDecide} />);
    await userEvent.click(screen.getByRole("button", { name: "Keep" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Nothing was changed");
    expect(screen.getByText("Title a")).toBeInTheDocument();
  });
});
