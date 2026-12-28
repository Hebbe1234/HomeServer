import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { FilmNight, FilmNightItem } from "../api/filmNight";
import type { StreamingNow } from "../api/streaming";
import type { ContrarianPick } from "../api/contrarian";
import { FilmNightCard, filmNightText, isFilmNightDay, streamingText } from "./FilmNightCard";

// 2026-11-26 is a Thursday, 27 Friday, 28 Saturday, 25 Wednesday, 29 Sunday (local time).
const THURSDAY = new Date(2026, 10, 26, 10, 0);
const WEDNESDAY = new Date(2026, 10, 25, 10, 0);
const SUNDAY = new Date(2026, 10, 29, 10, 0);

function item(extra: Partial<FilmNightItem>): FilmNightItem {
  return { title: "X", year: null, source: "shelf", seen: false, venue: null, start: null, url: null, ...extra };
}

function night(extra: Partial<FilmNight> = {}): FilmNight {
  return {
    cinema_on_watchlist: [
      item({ title: "Anatomy of a Fall", source: "cinema", venue: "Biffen", start: new Date(2026, 10, 26, 19, 45).toISOString() }),
    ],
    shelf_on_watchlist: [item({ title: "Perfect Days" })],
    shelf_other: [item({ title: "Heat" })],
    as_of: new Date(2026, 10, 26, 9, 0).toISOString(),
    stale: false,
    ...extra,
  };
}

describe("isFilmNightDay", () => {
  it("is Thursday to Saturday only", () => {
    expect([25, 26, 27, 28, 29].map((d) => isFilmNightDay(new Date(2026, 10, d, 12)))).toEqual([false, true, true, true, false]);
  });
});

describe("FilmNightCard", () => {
  it("shows the cinema match and the shelf suggestion on Thursday", () => {
    render(<FilmNightCard filmNight={night()} now={THURSDAY} />);
    expect(
      screen.getByText("Anatomy of a Fall is at Biffen Thursday 19:45, and Perfect Days is on your shelf"),
    ).toBeInTheDocument();
  });

  it("is hidden on other days", () => {
    for (const day of [WEDNESDAY, SUNDAY]) {
      const { container } = render(<FilmNightCard filmNight={night()} now={day} />);
      expect(container).toBeEmptyDOMElement();
    }
  });

  it("is hidden when stale, empty or missing", () => {
    for (const data of [night({ stale: true }), night({ cinema_on_watchlist: [], shelf_on_watchlist: [], shelf_other: [] }), null]) {
      const { container } = render(<FilmNightCard filmNight={data} now={THURSDAY} />);
      expect(container).toBeEmptyDOMElement();
    }
  });
});

describe("filmNightText", () => {
  it("falls back to the shelf alone", () => {
    expect(filmNightText(night({ cinema_on_watchlist: [], shelf_on_watchlist: [] }))).toBe("Heat is on your shelf");
  });

  it("falls back to the cinema alone", () => {
    expect(filmNightText(night({ shelf_on_watchlist: [], shelf_other: [] }))).toBe("Anatomy of a Fall is at Biffen Thursday 19:45");
  });

  it("skips films already seen", () => {
    const text = filmNightText(night({ shelf_on_watchlist: [item({ title: "Perfect Days", seen: true })] }));
    expect(text).toContain("Heat is on your shelf");
  });
});

function streaming(extra: Partial<StreamingNow> = {}): StreamingNow {
  return {
    films: [
      { title: "Alpha", year: 2020, link: "a", available_since: "2026-12-02", services: ["Netflix"] },
      { title: "Beta", year: null, link: "b", available_since: "2026-12-01", services: ["Max"] },
    ],
    attribution: "Streaming data from JustWatch, via TMDB.",
    as_of: new Date(2026, 10, 26, 3, 0).toISOString(),
    stale: false,
    ...extra,
  };
}

describe("streamingText", () => {
  it("lists the new arrivals with their service", () => {
    expect(streamingText(streaming())).toBe("New on your services: Alpha (Netflix), Beta (Max)");
  });

  it("is null when nothing arrived or the data is stale", () => {
    expect(streamingText(streaming({ films: [] }))).toBeNull();
    expect(streamingText(streaming({ stale: true }))).toBeNull();
    expect(streamingText(null)).toBeNull();
  });
});

describe("FilmNightCard streaming section", () => {
  it("shows the section without a provider notice on Thursday", () => {
    render(<FilmNightCard filmNight={night()} streaming={streaming()} now={THURSDAY} />);
    expect(screen.getByText(/New on your services: Alpha \(Netflix\)/)).toBeInTheDocument();
    expect(screen.queryByText(/TMDB|JustWatch/)).not.toBeInTheDocument();
  });

  it("shows the section even without cinema or shelf ideas", () => {
    render(
      <FilmNightCard
        filmNight={night({ cinema_on_watchlist: [], shelf_on_watchlist: [], shelf_other: [] })}
        streaming={streaming()}
        now={THURSDAY}
      />,
    );
    expect(screen.getByText(/New on your services/)).toBeInTheDocument();
  });

  it("hides the section when empty", () => {
    render(<FilmNightCard filmNight={night()} streaming={streaming({ films: [] })} now={THURSDAY} />);
    expect(screen.queryByText(/New on your services/)).not.toBeInTheDocument();
    expect(screen.queryByText(/JustWatch/)).not.toBeInTheDocument();
  });
});

describe("FilmNightCard contrarian line", () => {
  const contrarian: ContrarianPick = {
    id: 1,
    month: "2026-11",
    tmdb_id: 3,
    title: "Stalker",
    year: 1979,
    poster_path: null,
    reason: "r",
    available_on: "streaming",
    verdict: null,
    verdict_at: null,
  };

  it("adds the pick on a film night day, even when nothing else is planned", () => {
    render(<FilmNightCard filmNight={null} contrarian={contrarian} now={THURSDAY} />);
    expect(screen.getByText("Contrarian pick: Stalker (1979), on your streaming services")).toBeInTheDocument();
  });

  it("is hidden on other days or once a verdict is given", () => {
    for (const [c, day] of [
      [contrarian, WEDNESDAY],
      [{ ...contrarian, verdict: "loved" as const }, THURSDAY],
    ] as const) {
      const { container } = render(<FilmNightCard filmNight={null} contrarian={c} now={day} />);
      expect(container).toBeEmptyDOMElement();
    }
  });
});
