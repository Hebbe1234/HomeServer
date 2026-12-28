import { describe, expect, it } from "vitest";

import type { EventKind, WhatsOnEvent } from "./api/whatsOn";
import { buildComingUp, buildLayout, chipOf } from "./whatsOn";

function ev(kind: EventKind, title: string, start: string, over: Partial<WhatsOnEvent> = {}): WhatsOnEvent {
  return {
    kind,
    title,
    venue: "Kino",
    start: `${start}:00+01:00`,
    end: null,
    url: "https://v.example/1",
    language: null,
    three_d: null,
    price: null,
    free: false,
    seen: false,
    ...over,
  };
}

const THURSDAY = "2026-11-26";
const MONDAY = "2026-11-23";

describe("chipOf", () => {
  it("maps the minor kinds to culture", () => {
    expect(chipOf("film")).toBe("film");
    expect(chipOf("exhibition")).toBe("culture");
    expect(chipOf("market")).toBe("culture");
    expect(chipOf("sport")).toBe("culture");
    expect(chipOf("library")).toBe("library");
  });
});

describe("buildLayout", () => {
  const events = [
    ev("concert", "Band", "2026-11-26T20:00"),
    ev("film", "Dune", "2026-11-27T20:30", { venue: "Kino B" }),
    ev("film", "Dune", "2026-11-27T18:00", { venue: "Kino A", three_d: true }),
    ev("film", "Dune", "2026-11-27T21:00", { venue: "Kino A" }),
    ev("theatre", "Play", "2026-11-29T19:00"),
    ev("exhibition", "Art", "2026-12-01T10:00"),
    ev("concert", "Too far", "2026-12-05T20:00"),
    ev("concert", "Yesterday", "2026-11-25T20:00"),
  ];

  it("keeps only the next seven days and skips empty days", () => {
    const { weekend, rest } = buildLayout(events, "all", MONDAY);
    expect(weekend).toEqual([]);
    expect(rest.map((d) => d.date)).toEqual(["2026-11-25", "2026-11-26", "2026-11-27", "2026-11-29"]);
  });

  it("puts the weekend first from Thursday to Sunday", () => {
    const { weekend, rest } = buildLayout(events, "all", THURSDAY);
    expect(weekend.map((d) => d.date)).toEqual(["2026-11-27", "2026-11-29"]);
    expect(rest.map((d) => d.date)).toEqual(["2026-11-26", "2026-12-01"]);
    expect(buildLayout(events, "all", "2026-11-29").weekend.map((d) => d.date)).toEqual(["2026-11-29"]);
  });

  it("does not lead with the weekend on a Wednesday", () => {
    expect(buildLayout(events, "all", "2026-11-25").weekend).toEqual([]);
  });

  it("groups films by film with times per cinema, and others one by one", () => {
    const { weekend } = buildLayout(events, "all", THURSDAY);
    const friday = weekend[0]?.entries ?? [];
    expect(friday).toHaveLength(1);
    const dune = friday[0];
    if (dune?.type !== "film") throw new Error("expected a film entry");
    expect(dune.venues.map((v) => v.venue)).toEqual(["Kino A", "Kino B"]);
    expect((dune.venues[0]?.showings ?? []).map((s) => [s.time, s.detail])).toEqual([
      ["18:00", "3D"],
      ["21:00", null],
    ]);
    const sunday = weekend[1]?.entries[0];
    expect(sunday).toMatchObject({ type: "event", title: "Play", venue: "Kino", time: "19:00" });
  });

  it("filters by chip", () => {
    const all = (chip: Parameters<typeof buildLayout>[1]) =>
      buildLayout(events, chip, THURSDAY).rest.concat(buildLayout(events, chip, THURSDAY).weekend);
    expect(all("concert").map((d) => d.date)).toEqual(["2026-11-26"]);
    expect(all("culture").flatMap((d) => d.entries.map((e) => e.title))).toEqual(["Art"]);
    expect(all("film")).toHaveLength(1);
  });

  it("marks a film seen when any showing is", () => {
    const { rest } = buildLayout(
      [ev("film", "Dune", "2026-11-23T18:00"), ev("film", "Dune", "2026-11-23T20:00", { seen: true })],
      "all",
      MONDAY,
    );
    expect(rest[0]?.entries[0]).toMatchObject({ seen: true });
  });
});

describe("buildComingUp", () => {
  const events = [
    ev("concert", "This week", "2026-11-29T20:00"),
    ev("concert", "Band", "2026-12-12T20:00"),
    ev("theatre", "Play", "2027-01-09T19:00"),
    ev("theatre", "Play", "2027-02-02T19:00"),
    ev("theatre", "Play", "2027-01-08T19:00"),
    ev("film", "Dune", "2026-12-20T18:00"),
    ev("exhibition", "Art", "2026-12-20T10:00"),
  ];

  it("lists concerts and theatre after the seven days, by month", () => {
    const months = buildComingUp(events, "all", MONDAY);
    expect(months.map((m) => [m.month, m.entries.map((e) => e.title)])).toEqual([
      ["2026-12", ["Band"]],
      ["2027-01", ["Play"]],
    ]);
  });

  it("shows a run once, on its first date, with the number of later dates", () => {
    const play = buildComingUp(events, "theatre", MONDAY)[0]?.entries[0];
    expect(play).toMatchObject({ date: "2027-01-08", time: "19:00", more: 2 });
  });

  it("leaves out a show that already plays this week", () => {
    const run = [ev("theatre", "Long run", "2026-11-28T19:00"), ev("theatre", "Long run", "2026-12-12T19:00")];
    expect(buildComingUp(run, "all", MONDAY)).toEqual([]);
  });

  it("follows the chips", () => {
    expect(buildComingUp(events, "concert", MONDAY).map((m) => m.month)).toEqual(["2026-12"]);
    for (const chip of ["film", "library", "culture"] as const) {
      expect(buildComingUp(events, chip, MONDAY)).toEqual([]);
    }
  });
});
