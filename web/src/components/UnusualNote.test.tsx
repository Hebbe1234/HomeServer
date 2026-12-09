import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { UnusualDay } from "../api/weatherUnusual";
import { UnusualNote, unusualFor } from "./UnusualNote";

const DAY: UnusualDay = {
  day: "2026-12-09",
  direction: "cold",
  temp_c: -8,
  median_c: 3,
  phrase: "Coldest 9 December since 2010",
};

describe("UnusualNote", () => {
  it("shows the phrase on an unusual day", () => {
    render(<UnusualNote unusual={DAY} />);
    expect(screen.getByText("Coldest 9 December since 2010")).toBeInTheDocument();
  });

  it("renders nothing on a normal day", () => {
    expect(render(<UnusualNote unusual={null} />).container).toBeEmptyDOMElement();
  });

  it("picks the entry for the viewed day only", () => {
    expect(unusualFor([DAY], "2026-12-09")).toBe(DAY);
    expect(unusualFor([DAY], "2026-12-10")).toBeNull();
    expect(unusualFor([], "2026-12-09")).toBeNull();
    expect(unusualFor(null, "2026-12-09")).toBeNull();
  });
});
