import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { SourcesRow } from "../components/SourcesRow";
import { registerSourcePages } from "./index";
import { clearSourcePages } from "./registry";

afterEach(clearSourcePages);

describe("Dev badge", () => {
  const badge = (enabled: boolean) => [{ id: "github", label: "Dev", enabled, count: null, stale: false, error: null }];

  it("appears only when the source is enabled", () => {
    registerSourcePages();
    const { rerender } = render(<SourcesRow badges={badge(true)} />);
    expect(screen.getByRole("link", { name: "Dev" })).toHaveAttribute("href", "#/s/github");
    rerender(<SourcesRow badges={badge(false)} />);
    expect(screen.queryByRole("link", { name: "Dev" })).toBeNull();
  });
});
