import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ArrItem, ArrShelf } from "../api/arrShelf";
import type { ShelfTrim } from "../api/shelfTrim";
import { ArrShelfNote, arrDiskText, arrShelfText, shelfTrimText } from "./ArrShelfNote";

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

describe("shelfTrimText", () => {
  const disk = { path: "/data", percent: 87.4, threshold: 85, days_left: null };
  const cand = (service: string, gb: number) => ({
    key: `${service}:${gb}`,
    title: "T",
    service,
    size_gb: gb,
    score: 10,
    reason: "",
  });
  const trim = (...c: ReturnType<typeof cand>[]): ShelfTrim => ({
    candidates: c,
    freed_gb: 0,
    as_of: "2026-12-11T12:00:00Z",
    stale: false,
  });

  it("names the disk percent, the film count and the GB", () => {
    const t = trim(cand("radarr", 10), cand("radarr", 12), cand("radarr", 8), cand("radarr", 8.4));
    expect(shelfTrimText(shelf({ disk }), t)).toBe("Disk 87 percent: 4 films could free 38 GB");
  });

  it("says titles when a series is among them, and singular for one", () => {
    expect(shelfTrimText(shelf({ disk }), trim(cand("radarr", 5), cand("sonarr", 5)))).toBe(
      "Disk 87 percent: 2 titles could free 10 GB",
    );
    expect(shelfTrimText(shelf({ disk }), trim(cand("radarr", 5)))).toBe(
      "Disk 87 percent: 1 film could free 5 GB",
    );
  });

  it("is absent below the warn threshold, without candidates or when stale", () => {
    const t = trim(cand("radarr", 5));
    expect(shelfTrimText(shelf({ disk: null }), t)).toBeNull();
    expect(shelfTrimText(shelf({ disk }), trim())).toBeNull();
    expect(shelfTrimText(shelf({ disk }), { ...t, stale: true })).toBeNull();
    expect(shelfTrimText(shelf({ disk }), null)).toBeNull();
  });

  it("renders as a line in the note only while the disk warns", () => {
    const t = trim(cand("radarr", 5));
    render(<ArrShelfNote shelf={shelf({ disk })} trim={t} />);
    expect(screen.getByText("Disk 87 percent: 1 film could free 5 GB")).toBeInTheDocument();
  });
});
