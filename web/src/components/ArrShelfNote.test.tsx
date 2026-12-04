import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ArrItem, ArrShelf } from "../api/arrShelf";
import { ArrShelfNote, arrDiskText, arrShelfText } from "./ArrShelfNote";

function item(title: string, subtitle = ""): ArrItem {
  return { service: "sonarr", title, subtitle, at: null };
}

function shelf(extra: Partial<ArrShelf> = {}): ArrShelf {
  return {
    arrived: [item("Show A", "S01E04 Four"), item("Film One")],
    upcoming: [],
    downloading: 0,
    disk: null,
    as_of: "2026-12-04T12:00:00Z",
    stale: false,
    ...extra,
  };
}

describe("ArrShelfNote", () => {
  it("lists what arrived, with episode codes", () => {
    render(<ArrShelfNote shelf={shelf()} />);
    expect(
      screen.getByText("New on your shelf: Show A S01E04, Film One"),
    ).toBeInTheDocument();
  });

  it("is hidden when nothing is new", () => {
    const { container } = render(
      <ArrShelfNote shelf={shelf({ arrived: [] })} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("is hidden without data or when the data is stale", () => {
    expect(arrShelfText(null)).toBeNull();
    expect(arrShelfText(shelf({ stale: true }))).toBeNull();
  });

  it("caps the titles", () => {
    const many = ["A", "B", "C", "D", "E"].map((t) => item(t));
    expect(arrShelfText(shelf({ arrived: many }))).toBe(
      "New on your shelf: A, B, C and 2 more",
    );
  });

  it("warns about the media disk even when nothing is new", () => {
    const disk = {
      path: "/data",
      percent: 87.6,
      threshold: 85,
      days_left: 12.4,
    };
    render(<ArrShelfNote shelf={shelf({ arrived: [], disk })} />);
    expect(screen.getByRole("status")).toHaveTextContent(
      "Media disk /data 88% full (limit 85%), about 12 days left",
    );
    expect(screen.queryByText(/New on your shelf/)).toBeNull();
  });

  it("leaves the days out when the runway cannot tell", () => {
    const disk = { path: "/data", percent: 90, threshold: 85, days_left: null };
    expect(arrDiskText(shelf({ disk }))).toBe(
      "Media disk /data 90% full (limit 85%)",
    );
  });
});
