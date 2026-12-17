import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { BreakingItem } from "../api/news";
import { BreakingBanner } from "./BreakingBanner";

const a: BreakingItem = { id: "a", title: "Bridge closed after crash", link: "https://news.example/a", source: "DR", published: "2026-12-17T11:53:00Z", minutes_ago: 7 };
const b: BreakingItem = { id: "b", title: "Storm warning for the coast", link: "https://news.example/b", source: "TV 2", published: "2026-12-17T11:30:00Z", minutes_ago: 30 };
const c: BreakingItem = { id: "c", title: "Fire at the harbour", link: "https://news.example/c", source: "Nordjyske", published: "2026-12-17T10:00:00Z", minutes_ago: 120 };

describe("BreakingBanner", () => {
  it("renders nothing without items", () => {
    const { container } = render(<BreakingBanner items={[]} onDismiss={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing while there is no answer yet", () => {
    const { container } = render(<BreakingBanner items={null} onDismiss={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows source, headline and age, and opens the article in a new tab", () => {
    render(<BreakingBanner items={[a]} onDismiss={() => {}} />);
    expect(screen.getByText("DR")).toBeInTheDocument();
    expect(screen.getByText("7 min ago")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "Bridge closed after crash" });
    expect(link).toHaveAttribute("href", "https://news.example/a");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
    expect(screen.queryByText(/more/)).toBeNull();
  });

  it("says just now for a fresh item and hours for old ones", () => {
    render(<BreakingBanner items={[{ ...a, minutes_ago: 0 }]} onDismiss={() => {}} />);
    expect(screen.getByText("just now")).toBeInTheDocument();
  });

  it("with several items shows the newest and +N more that expands the list", () => {
    render(<BreakingBanner items={[a, b, c]} onDismiss={() => {}} />);
    expect(screen.getByRole("link", { name: "Bridge closed after crash" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Storm warning for the coast" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "+2 more" }));
    expect(screen.getByRole("link", { name: "Storm warning for the coast" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Fire at the harbour" })).toBeInTheDocument();
    expect(screen.getByText("2 h ago")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "+2 more" })).toBeNull();
  });

  it("the close button dismisses that item", () => {
    const onDismiss = vi.fn();
    render(<BreakingBanner items={[a, b]} onDismiss={onDismiss} />);
    fireEvent.click(screen.getByRole("button", { name: "Dismiss: Bridge closed after crash" }));
    expect(onDismiss).toHaveBeenCalledWith("a");
  });
});
