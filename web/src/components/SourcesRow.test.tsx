import { render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { SourceBadge } from "../api/sourceBadges";
import { clearSourcePages, registerSourcePage } from "../pages/registry";
import { SourcesRow } from "./SourcesRow";

function badge(extra: Partial<SourceBadge> & Pick<SourceBadge, "id" | "label">): SourceBadge {
  return { count: null, stale: false, error: null, enabled: true, ...extra };
}

beforeEach(() => clearSourcePages());
afterEach(() => clearSourcePages());

describe("SourcesRow", () => {
  it("renders pills as links to the source page", () => {
    render(<SourcesRow badges={[badge({ id: "github", label: "GitHub" })]} />);
    const link = screen.getByRole("link", { name: "GitHub" });
    expect(link).toHaveAttribute("href", "#/s/github");
    expect(link).toHaveClass("source-pill");
  });

  it("links to the engine room", () => {
    render(<SourcesRow badges={[badge({ id: "a", label: "Alpha" })]} />);
    expect(screen.getByRole("link", { name: "Engine room" })).toHaveAttribute("href", "#/engine");
  });

  it("shows the count only when it is not null", () => {
    render(
      <SourcesRow
        badges={[badge({ id: "a", label: "Alpha", count: 3 }), badge({ id: "b", label: "Beta" })]}
      />,
    );
    expect(screen.getByRole("link", { name: "Alpha 3" })).toBeInTheDocument();
    expect(screen.getByText("3")).toHaveClass("source-pill-count");
    expect(screen.getByRole("link", { name: "Beta" })).toBeInTheDocument();
  });

  it("marks a stale pill", () => {
    render(<SourcesRow badges={[badge({ id: "a", label: "Alpha", stale: true })]} />);
    const link = screen.getByRole("link", { name: /Alpha/ });
    expect(link).toHaveClass("source-pill-stale");
    expect(link).toHaveTextContent("old");
  });

  it("marks an error pill with a dot", () => {
    render(<SourcesRow badges={[badge({ id: "a", label: "Alpha", error: "boom" })]} />);
    const link = screen.getByRole("link", { name: /Alpha/ });
    expect(link).toHaveClass("source-pill-error");
    expect(screen.getByLabelText("error")).toBeInTheDocument();
  });

  it("hides disabled badges", () => {
    render(
      <SourcesRow
        badges={[badge({ id: "a", label: "Alpha", enabled: false }), badge({ id: "b", label: "Beta" })]}
      />,
    );
    expect(screen.queryByRole("link", { name: "Alpha" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Beta" })).toBeInTheDocument();
  });

  it("does not render card entries as pills", () => {
    registerSourcePage({ id: "a", label: "Alpha", Page: () => null, entry: "card" });
    render(<SourcesRow badges={[badge({ id: "a", label: "Alpha" }), badge({ id: "b", label: "Beta" })]} />);
    expect(screen.queryByRole("link", { name: "Alpha" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Beta" })).toBeInTheDocument();
  });

  it("hides the whole row when nothing is enabled", () => {
    const { container } = render(<SourcesRow badges={[badge({ id: "a", label: "Alpha", enabled: false })]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("hides the row without badges (request failed)", () => {
    const { container } = render(<SourcesRow badges={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows a new dot only for fresh sources whose page exists", () => {
    const Page = () => null;
    registerSourcePage({ id: "a", label: "Alpha", Page });
    registerSourcePage({ id: "b", label: "Beta", Page });
    render(
      <SourcesRow
        badges={[badge({ id: "a", label: "Alpha" }), badge({ id: "b", label: "Beta" }), badge({ id: "c", label: "Gamma" })]}
        fresh={new Set(["a", "c"])}
      />,
    );
    expect(screen.getByRole("link", { name: /Alpha/ })).toContainElement(screen.getByRole("img", { name: "new" }));
    expect(within(screen.getByRole("link", { name: "Beta" })).queryByRole("img")).toBeNull();
    expect(within(screen.getByRole("link", { name: "Gamma" })).queryByRole("img")).toBeNull();
    expect(screen.getAllByRole("img", { name: "new" })).toHaveLength(1);
  });
});

describe("the News button", () => {
  it("sits under Sources with the number of stories and opens The Edition", () => {
    render(<SourcesRow badges={null} newsCount={7} />);
    const link = within(screen.getByRole("navigation", { name: "Sources" })).getByRole("link", { name: "News 7" });
    expect(link).toHaveAttribute("href", "#/edition");
    expect(link).toHaveClass("source-pill");
  });

  it("is absent without an edition", () => {
    const { container } = render(<SourcesRow badges={null} newsCount={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
