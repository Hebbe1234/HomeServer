import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { EventKind, WhatsOn, WhatsOnEvent } from "../../api/whatsOn";
import { SourcesRow } from "../../components/SourcesRow";
import { registerSourcePages } from "../../pages/index";
import { clearSourcePages } from "../../pages/registry";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { fakeHub, json, renderWith, settle } from "../testHub";
import type { View } from "../types";
import { whatsOnCatalog } from "./catalog";

const NOW = new Date(2026, 10, 26, 12, 0); // Thursday 26 Nov, local time

function ev(kind: EventKind, title: string, start: string, over: Partial<WhatsOnEvent> = {}): WhatsOnEvent {
  return {
    kind,
    title,
    venue: "Kino",
    start: `${start}:00+01:00`,
    end: null,
    url: `https://v.example/${title}`,
    language: null,
    three_d: null,
    price: null,
    free: false,
    seen: false,
    ...over,
  };
}

const EVENTS = [
  ev("concert", "Band", "2026-11-26T20:00", { venue: "Skraaen" }),
  ev("film", "Dune", "2026-11-27T18:00", { seen: true }),
  ev("film", "Dune", "2026-11-27T21:00", { seen: true, three_d: true }),
  ev("film", "Alien", "2026-11-27T19:30"),
  ev("exhibition", "Art", "2026-11-28T10:00", { venue: "Museum" }),
  ev("library", "Knitting", "2026-11-28T14:00", { venue: "Hovedbiblioteket", free: true }),
  ev("library", "Lecture", "2026-11-28T16:00", { venue: "Nibe" }),
];


afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  clearSourcePages();
});

async function showRaw(view: View, always = false) {
  return renderWith(
    whatsOnCatalog,
    <PageData needsToday={false}>
      <SectionHost meta={whatsOnCatalog[0]!} view={view} always={always} />
    </PageData>,
  );
}

/** Serves the events (404-free) and draws the section; `guest` makes it a guest's screen. */
async function show(body: Partial<WhatsOn>, view: View = "full", guest = false, fixedNow = true) {
  const full: WhatsOn = { events: [], as_of: null, stale: false, ...body };
  fakeHub({
    "/whats-on": () => json(full),
    "/guest-mode": () => json({ active: guest, reason: guest ? "manual" : null, until: null }),
  });
  if (fixedNow) vi.setSystemTime(NOW);
  const result = await showRaw(view);
  if (full.events.length > 0) await waitFor(() => expect(document.body.textContent).not.toBe(""));
  await settle();
  return result;
}

describe("WhatsOnView", () => {
  it("leads with the weekend, skips empty days and groups films", async () => {
    await show({ events: EVENTS });
    const headings = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(headings).toEqual(["Friday 27 November", "Saturday 28 November", "Thursday 26 November"]);
    expect(screen.getByRole("heading", { name: "This weekend" })).toBeInTheDocument();
    const friday = within(screen.getByRole("region", { name: "Friday 27 November" }));
    expect(friday.getAllByText("Dune")).toHaveLength(1);
    expect(friday.getByText("18:00")).toBeInTheDocument();
    expect(friday.getByText(/21:00/)).toBeInTheDocument();
  });

  it("shows a quiet seen tag only on seen films", async () => {
    await show({ events: EVENTS });
    expect(screen.getAllByText("Seen")).toHaveLength(1);
  });

  it("opens the venue page in a new tab", async () => {
    await show({ events: EVENTS });
    const link = screen.getByRole("link", { name: /Band/ });
    expect(link).toHaveAttribute("href", "https://v.example/Band");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });

  it("filters library events and marks the free ones", async () => {
    await show({ events: EVENTS });
    fireEvent.click(screen.getByRole("button", { name: "Library" }));
    expect(screen.getByText("Knitting")).toBeInTheDocument();
    expect(screen.getByText("Lecture")).toBeInTheDocument();
    expect(screen.queryByText("Art")).toBeNull();
    expect(screen.getAllByText("Gratis")).toHaveLength(1);
  });

  it("filters with chips without a reload", async () => {
    await show({ events: EVENTS });
    fireEvent.click(screen.getByRole("button", { name: "Concert" }));
    expect(screen.getByRole("button", { name: "Concert" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Band")).toBeInTheDocument();
    expect(screen.queryByText("Dune")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Culture" }));
    expect(screen.getByText("Art")).toBeInTheDocument();
    expect(screen.queryByText("Band")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Theatre" }));
    expect(screen.getByText("Nothing on in the next 7 days")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    expect(screen.getByText("Dune")).toBeInTheDocument();
  });
});

describe("Coming up", () => {
  const later = [
    ev("concert", "December gig", "2026-12-12T20:00", { venue: "Musikkens Hus" }),
    ev("theatre", "January play", "2027-01-09T19:00"),
    ev("theatre", "January play", "2027-01-10T19:00"),
    ev("concert", "March gig", "2027-03-05T20:00"),
  ];

  it("lists later shows under month headings", async () => {
    await show({ events: later });
    expect(screen.getByRole("heading", { name: "Coming up" })).toBeInTheDocument();
    const december = within(screen.getByRole("region", { name: "December 2026" }));
    expect(december.getByRole("link", { name: /December gig/ })).toHaveTextContent("Sat 12 · 20:00");
    const january = within(screen.getByRole("region", { name: "January 2027" }));
    expect(january.getByText("+1 more date")).toBeInTheDocument();
  });

  it("holds back months after the second until asked", async () => {
    await show({ events: later });
    expect(screen.queryByText("March gig")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show later months" }));
    expect(screen.getByText("March gig")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show later months" })).toBeNull();
  });

  it("is left out when there is nothing later", async () => {
    await show({ events: EVENTS });
    expect(screen.queryByRole("heading", { name: "Coming up" })).toBeNull();
  });
});


function isoSoon(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T23:59`;
}

describe("the What's on section", () => {
  it("loads and shows the events with their age", async () => {
    await show({ events: [ev("concert", "Band", isoSoon())], as_of: new Date().toISOString() }, "full", false, false);
    expect(await screen.findByText("Band")).toBeInTheDocument();
    expect(screen.getByText(/Updated .* ago/)).toBeInTheDocument();
  });

  it("warns when the data is out of date", async () => {
    await show({ events: [ev("concert", "Band", isoSoon())], stale: true }, "full", false, false);
    expect(await screen.findByRole("status")).toHaveTextContent(/out of date/);
  });

  it("says in the mini view how much is on and what is next", async () => {
    await show({ events: EVENTS }, "mini");
    expect(await screen.findByText("6 things on in the next 7 days")).toBeInTheDocument();
    expect(screen.getByText("Next: Band at Skraaen")).toBeInTheDocument();
  });

  it("draws nothing when no events are stored, and nothing when the hub fails", async () => {
    fakeHub({ "/whats-on": () => json({ detail: "no events yet" }, 404) });
    await showRaw("full");
    expect(screen.queryByText("Nothing on in the next 7 days")).toBeNull();
    expect(document.body.textContent).toBe("");
    vi.unstubAllGlobals();
    fakeHub({ "/whats-on": () => json({}, 500) });
    await showRaw("medium");
    expect(document.body.textContent).toBe("");
  });

  it("is public: a guest still sees it", async () => {
    await show({ events: EVENTS }, "full", true);
    expect(await screen.findByText("Band")).toBeInTheDocument();
  });
});

describe("What's on badge", () => {
  const badge = (enabled: boolean) => [
    { id: "whats_on", label: "What's on", enabled, count: null, stale: false, error: null },
  ];

  it("appears only when the source is enabled", () => {
    registerSourcePages();
    const { rerender } = render(<SourcesRow badges={badge(true)} />);
    expect(screen.getByRole("link", { name: "What's on" })).toHaveAttribute("href", "#/s/whats_on");
    rerender(<SourcesRow badges={badge(false)} />);
    expect(screen.queryByRole("link", { name: "What's on" })).toBeNull();
  });
});

describe("film night on What's on", () => {
  const night = {
    cinema_on_watchlist: [
      { title: "Dune", year: 2026, source: "cinema", seen: false, venue: "Kino", start: "2026-11-27T19:00:00+01:00", url: null },
    ],
    shelf_on_watchlist: [],
    shelf_other: [],
    as_of: "2026-11-26T06:00:00Z",
    stale: false,
  };

  it("is drawn in the full view above the chips", async () => {
    fakeHub({ "/whats-on": () => json({ events: EVENTS, as_of: null, stale: false }), "/film-night": () => json(night) });
    vi.setSystemTime(NOW);
    await showRaw("full");
    await settle();
    const card = screen.getByRole("region", { name: "Film night" });
    expect(card).toHaveTextContent("Dune is at Kino Friday");
    const chips = screen.getByRole("group", { name: "Filter by kind" });
    expect(card.compareDocumentPosition(chips) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("one thing on", () => {
  it("is not called 1 things", async () => {
    await show({ events: [EVENTS[0]!] }, "mini");
    expect(screen.getByText("1 thing on in the next 7 days")).toBeInTheDocument();
  });
});
