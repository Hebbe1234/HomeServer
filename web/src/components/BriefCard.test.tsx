import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Brief } from "../api/brief";
import { BriefCard } from "./BriefCard";

const BRIEF: Brief = {
  date: "2026-11-24",
  text: "Good morning\n2 events today",
  as_of: "2026-11-24T06:00:00+01:00",
};

describe("BriefCard", () => {
  it("starts collapsed, then opens and closes by click and keyboard", async () => {
    const user = userEvent.setup();
    render(<BriefCard brief={BRIEF} />);
    const toggle = screen.getByRole("button", { name: /brief/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByText("2 events today")).not.toBeVisible();
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Good morning")).toBeVisible();
    expect(screen.getByText("2 events today")).toBeVisible();
    toggle.focus();
    await user.keyboard("{Enter}");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });

  it("renders nothing without a brief", () => {
    const { container } = render(<BriefCard brief={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing for empty text", () => {
    const { container } = render(<BriefCard brief={{ ...BRIEF, text: "  \n" }} />);
    expect(container).toBeEmptyDOMElement();
  });
});
