import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { EventKind, WhatsOn, WhatsOnEvent } from "../api/whatsOn";
import { SourcesRow } from "../components/SourcesRow";
import WhatsOnPage, { WhatsOnView } from "./WhatsOnPage";
import { registerSourcePages } from "./index";
import { clearSourcePages } from "./registry";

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
  clearSourcePages();
});

describe("WhatsOnView", () => {
  it("leads with the weekend, skips empty days and groups films", () => {
    render(<WhatsOnView events={EVENTS} now={NOW} />);
    const headings = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(headings).toEqual(["Friday 27 November", "Saturday 28 November", "Thursday 26 November"]);
    expect(screen.getByRole("heading", { name: "This weekend" })).toBeInTheDocument();
    const friday = within(screen.getByRole("region", { name: "Friday 27 November" }));
    expect(friday.getAllByText("Dune")).toHaveLength(1);
    expect(friday.getByText("18:00")).toBeInTheDocument();
    expect(friday.getByText(/21:00/)).toBeInTheDocument();
  });

  it("shows a quiet seen tag only on seen films", () => {
    render(<WhatsOnView events={EVENTS} now={NOW} />);
    expect(screen.getAllByText("Seen")).toHaveLength(1);
  });

  it("opens the venue page in a new tab", () => {
    render(<WhatsOnView events={EVENTS} now={NOW} />);
    const link = screen.getByRole("link", { name: /Band/ });
    expect(link).toHaveAttribute("href", "https://v.example/Band");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });

  it("filters library events and marks the free ones", () => {
    render(<WhatsOnView events={EVENTS} now={NOW} />);
    fireEvent.click(screen.getByRole("button", { name: "Library" }));
    expect(screen.getByText("Knitting")).toBeInTheDocument();
    expect(screen.getByText("Lecture")).toBeInTheDocument();
    expect(screen.queryByText("Art")).toBeNull();
    expect(screen.getAllByText("Gratis")).toHaveLength(1);
  });

  it("filters with chips without a reload", () => {
    render(<WhatsOnView events={EVENTS} now={NOW} />);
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

  it("lists later shows under month headings", () => {
    render(<WhatsOnView events={later} now={NOW} />);
    expect(screen.getByRole("heading", { name: "Coming up" })).toBeInTheDocument();
    const december = within(screen.getByRole("region", { name: "December 2026" }));
    expect(december.getByRole("link", { name: /December gig/ })).toHaveTextContent("Sat 12 · 20:00");
    const january = within(screen.getByRole("region", { name: "January 2027" }));
    expect(january.getByText("+1 more date")).toBeInTheDocument();
  });

  it("holds back months after the second until asked", () => {
    render(<WhatsOnView events={later} now={NOW} />);
    expect(screen.queryByText("March gig")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show later months" }));
    expect(screen.getByText("March gig")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show later months" })).toBeNull();
  });

  it("is left out when there is nothing later", () => {
    render(<WhatsOnView events={EVENTS} now={NOW} />);
    expect(screen.queryByRole("heading", { name: "Coming up" })).toBeNull();
  });
});

function serve(body: unknown, status = 200) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));
}

describe("WhatsOnPage", () => {
  it("loads and shows the events", async () => {
    const body: WhatsOn = { events: [ev("concert", "Band", isoSoon())], as_of: new Date().toISOString(), stale: false };
    serve(body);
    render(<WhatsOnPage />);
    expect(await screen.findByText("Band")).toBeInTheDocument();
  });

  it("treats 404 as nothing stored yet", async () => {
    serve({ detail: "no events yet" }, 404);
    render(<WhatsOnPage />);
    expect(await screen.findByText("No events stored yet")).toBeInTheDocument();
  });

  it("shows an error when the hub cannot be reached", async () => {
    serve({}, 500);
    render(<WhatsOnPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach What's on");
  });
});

function isoSoon(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T23:59`;
}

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
