import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { HubBanner } from "./HubBanner";

describe("HubBanner", () => {
  it("says the hub cannot be reached and when the screen was last updated", () => {
    render(<HubBanner lastGoodAt={new Date(2026, 10, 23, 19, 42)} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Can't reach the hub");
    expect(screen.getByText("last updated 19:42")).toBeInTheDocument();
  });

  it("shows only the banner when nothing was ever loaded", () => {
    render(<HubBanner lastGoodAt={null} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Can't reach the hub");
    expect(screen.queryByText(/last updated/)).toBeNull();
  });
});
