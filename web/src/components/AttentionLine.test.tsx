import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { AttentionItem } from "../api/attention";
import { AttentionLine } from "./AttentionLine";

const birthday: AttentionItem = { id: "birthday", text: "Mia turns 7 tomorrow", topic: "me" };
const disk: AttentionItem = { id: "arr-disk", text: "Media disk is 92% full", topic: "home" };

describe("AttentionLine", () => {
  it("renders nothing when null", () => {
    const { container } = render(<AttentionLine items={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing when empty", () => {
    const { container } = render(<AttentionLine items={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("links the first item to its topic page", () => {
    render(<AttentionLine items={[birthday]} />);
    const link = screen.getByRole("link", { name: "Mia turns 7 tomorrow" });
    expect(link).toHaveAttribute("href", "#/t/me");
    expect(screen.queryByText(/more/)).toBeNull();
  });

  it("shows +1 more for two items", () => {
    render(<AttentionLine items={[birthday, disk]} />);
    expect(screen.getByText("+1 more")).toBeInTheDocument();
    expect(screen.queryByText("Media disk is 92% full")).toBeNull();
  });
});
