import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BirthdayNote } from "../../components/BirthdayNote";
import { parseRoute, personHref } from "../../route";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { showSections } from "../showSections";
import { calls, fakeHub, json, renderWith, settle } from "../testHub";
import type { View } from "../types";
import { personCatalog } from "./catalog";
import { PersonNotice } from "./PersonNotice";
import { PersonSubject } from "./subject";

const FULL = {
  name: "Mette Hansen",
  aliases: ["Mette"],
  person_id: 3,
  birthday_id: 5,
  birthday: { month: 1, day: 4, next_date: "2027-01-04", days_until: 8, turning: 40, notes: "Likes tea" },
  gift_ideas: ["Tea pot"],
  circle: { last_seen: "2026-12-01", typical_gap_days: 35.4, ratio: 1.2, count: 7, target_gap_days: 30 },
  recent_events: [{ day: "2026-12-01", summary: "Lunch with Mette" }],
};

const ALL = personCatalog.map((m) => m.id);

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function hubWith(status: number, body: unknown, guest = false) {
  return fakeHub({
    "/guest-mode": () => json({ active: guest, reason: null, until: null }),
    "/people": () => json(body, status),
  });
}

async function page(name: string, ids: string[], view: View = "full", always = false) {
  // PersonSubject wraps what the page draws, so the sections find their person.
  const result = await renderWith(
    personCatalog,
    <PersonSubject name={name}>
      <PageData needsToday={false}>
        <PersonNotice />
        {ids.map((id, i) => (
          <SectionHost key={`${id}-${i}`} meta={personCatalog.find((m) => m.id === id)!} view={view} always={always} />
        ))}
      </PageData>
    </PersonSubject>,
  );
  for (let i = 0; i < 4; i++) await settle();
  return result;
}

describe("on the Person page", () => {
  it("shows every section of a full card", async () => {
    const hub = hubWith(200, FULL);
    await page("Mette Hansen", ALL);
    await screen.findByRole("heading", { name: "Birthday" });
    expect(hub).toHaveBeenCalledWith("/people?name=Mette%20Hansen", expect.anything());
    for (const h of ["Birthday", "Gift ideas", "Meetings", "Recent events"]) {
      expect(screen.getByRole("heading", { name: h })).toBeInTheDocument();
    }
    expect(screen.getByText("Tea pot")).toBeInTheDocument();
    expect(screen.getByText(/turns 40/)).toBeInTheDocument();
    expect(screen.getByText("Likes tea")).toBeInTheDocument();
    expect(screen.getByText(/usually every 35 days \(target 30\)/)).toBeInTheDocument();
    expect(screen.getByText("Also: Mette")).toBeInTheDocument();
  });

  it("asks the hub once for all the sections", async () => {
    const hub = hubWith(200, FULL);
    await page("Mette Hansen", ALL);
    expect(calls(hub, "/people")).toBeGreaterThanOrEqual(1);
    expect(calls(hub, "/people")).toBeLessThanOrEqual(2);
  });

  it("leaves out absent sections without empty headings", async () => {
    hubWith(200, {
      name: "Per",
      aliases: [],
      person_id: null,
      birthday_id: 9,
      birthday: { month: 2, day: 2, next_date: "2027-02-02", days_until: 1, turning: null, notes: null },
      gift_ideas: [],
      recent_events: null,
    });
    await page("Per", ALL);
    expect(screen.getByRole("heading", { name: "Birthday" })).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(1);
    expect(screen.queryByText(/Also:/)).toBeNull();
  });

  it("says so for an unknown or muted person", async () => {
    hubWith(404, { detail: "no such person" });
    const { container } = await page("Ghost", ALL);
    expect(screen.getByText("The hub does not know this person.")).toBeInTheDocument();
    expect(container.querySelector(".slot")).toBeNull();
  });

  it("shows an error when the hub fails, in every view", async () => {
    hubWith(500, {});
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await page("Mette", ALL, view);
      expect(screen.getByRole("alert")).toBeInTheDocument();
      expect(container.querySelector(".slot")).toBeNull();
      cleanup();
    }
  });

  it("draws the mini views in at most three lines", async () => {
    hubWith(200, FULL);
    await page("Mette Hansen", ALL, "mini");
    for (const title of ["Birthday", "Gift ideas", "Meetings", "Recent events"]) {
      const region = screen.getByRole("region", { name: title });
      expect(region.querySelectorAll(".mini-line").length).toBeLessThanOrEqual(3);
      expect(region).toHaveTextContent("Mette Hansen");
    }
    expect(screen.getByRole("region", { name: "Birthday" })).toHaveTextContent("in 8 days");
    expect(screen.getByRole("region", { name: "Meetings" })).toHaveTextContent("Every 35 days");
  });

  it("draws the medium view as the full one", async () => {
    hubWith(200, FULL);
    await page("Mette Hansen", ["person-gifts"], "medium");
    expect(screen.getByText("Tea pot")).toBeInTheDocument();
  });

  it("is private: a guest sees nothing", async () => {
    hubWith(200, FULL, true);
    const { container } = await page("Mette Hansen", ALL);
    expect(container.querySelector(".slot")).toBeNull();
    expect(screen.queryByText("Tea pot")).toBeNull();
  });

  it("can be drawn twice without a repeated id", async () => {
    hubWith(200, FULL);
    const { container } = await page("Mette Hansen", [...ALL, ...ALL]);
    const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
    expect(ids.length).toBeGreaterThan(0);
    expect(new Set(ids).size).toBe(ids.length);
  });
});

describe("placed outside the Person page", () => {
  it("asks which person, and asks the hub nothing before the answer", async () => {
    const hub = hubWith(200, FULL);
    await showSections(personCatalog, ["person-gifts"]);
    expect(screen.getByLabelText("Which person?")).toBeInTheDocument();
    expect(calls(hub, "/people")).toBe(0);
    expect(localStorage.length).toBe(0);
  });

  it("asks in the mini view too", async () => {
    hubWith(200, FULL);
    await showSections(personCatalog, ["person-gifts"], { view: "mini" });
    expect(screen.getByRole("region", { name: "Gift ideas" })).toHaveTextContent("Choose a person");
  });

  it("shows the chosen person in every copy", async () => {
    hubWith(200, FULL);
    await showSections(personCatalog, ["person-gifts", "person-birthday"]);
    const inputs = screen.getAllByLabelText("Which person?");
    fireEvent.change(inputs[0]!, { target: { value: " Mette Hansen " } });
    fireEvent.submit(inputs[0]!.closest("form")!);
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getByText("Tea pot")).toBeInTheDocument();
    expect(screen.getByText(/turns 40/)).toBeInTheDocument();
    expect(localStorage.getItem("person-section-name")).toBe("Mette Hansen");
  });

  it("remembers the choice", async () => {
    localStorage.setItem("person-section-name", "Mette Hansen");
    hubWith(200, FULL);
    await showSections(personCatalog, ["person-gifts"]);
    expect(screen.getByText("Tea pot")).toBeInTheDocument();
    expect(screen.queryByLabelText("Which person?")).toBeNull();
  });
});

describe("changing the chosen person", () => {
  const choose = async (name: string) => {
    fireEvent.change(screen.getAllByLabelText("Which person?")[0]!, { target: { value: name } });
    fireEvent.submit(screen.getAllByLabelText("Which person?")[0]!.closest("form")!);
    for (let i = 0; i < 4; i++) await settle();
  };
  const byName = () =>
    fakeHub({
      "/people": (url) => {
        const name = decodeURIComponent(url.split("name=")[1] ?? "");
        if (name === "Mettte") return json({ detail: "no such person" }, 404);
        if (name === "Per") return json({ name: "Per", aliases: [], person_id: 1, birthday_id: null, gift_ideas: [] });
        return json(FULL);
      },
    });

  it("shows whose card each section is, with a control that asks again", async () => {
    localStorage.setItem("person-section-name", "Mette Hansen");
    byName();
    await showSections(personCatalog, ["person-gifts", "person-birthday"]);
    expect(screen.getAllByText("Mette Hansen")).toHaveLength(2);
    fireEvent.click(screen.getAllByRole("button", { name: "Change" })[0]!);
    expect(screen.getByLabelText("Which person?")).toBeInTheDocument();
    await choose("Per");
    expect(localStorage.getItem("person-section-name")).toBe("Per");
    expect(screen.queryByText("Tea pot")).toBeNull();
    expect(screen.queryByLabelText("Which person?")).toBeNull();
    // A person without ideas still has the control.
    expect(screen.getByText("No gift ideas stored")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Change" })).toHaveLength(2);
  });

  it("asks again when the hub does not know the name, in every view", async () => {
    for (const view of ["mini", "medium", "full"] as const) {
      localStorage.setItem("person-section-name", "Mettte");
      byName();
      await showSections(personCatalog, ["person-gifts"], { view });
      expect(screen.getByText("I do not know Mettte")).toBeInTheDocument();
      if (view === "mini") fireEvent.click(screen.getByRole("button", { name: "Change" }));
      await choose("Mette Hansen");
      expect(screen.queryByText("I do not know Mettte")).toBeNull();
      expect(screen.getByText(view === "mini" ? "1 idea" : "Tea pot", { exact: false })).toBeInTheDocument();
      cleanup();
    }
  });

  it("keeps the Change control when the hub cannot be reached", async () => {
    for (const view of ["mini", "medium", "full"] as const) {
      localStorage.setItem("person-section-name", "Mette Hansen");
      hubWith(500, {});
      await showSections(personCatalog, ["person-gifts"], { view });
      expect(screen.getByText("Could not reach Mette Hansen")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Change" }));
      expect(screen.getByLabelText("Which person?")).toBeInTheDocument();
      cleanup();
    }
  });

  it("offers no change on the Person page, and wraps the card as the page did", async () => {
    hubWith(200, FULL);
    const { container } = await page("Mette Hansen", ["person-gifts"]);
    expect(screen.queryByRole("button", { name: "Change" })).toBeNull();
    expect(container.querySelector(".person-card .person-section")).not.toBeNull();
  });

  it("takes the aliases away when guests arrive", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let guest = false;
    fakeHub({
      "/guest-mode": () => json({ active: guest, reason: null, until: null }),
      "/people": () => json(FULL),
    });
    await page("Mette Hansen", ["person-gifts"]);
    expect(screen.getByText("Also: Mette")).toBeInTheDocument();
    guest = true;
    await act(() => vi.advanceTimersByTimeAsync(61_000));
    expect(screen.queryByText("Also: Mette")).toBeNull();
    vi.useRealTimers();
  });
});

describe("person links", () => {
  it("round-trips a name through the route", () => {
    expect(parseRoute(personHref("Mette Hansen"))).toEqual({ kind: "person", name: "Mette Hansen" });
  });

  it("links the name in the birthday note", () => {
    render(
      <BirthdayNote birthdays={[{ name: "Mette", date: "2027-01-04", days_until: 3, turning: null, notes: null, gift_ideas: [] }]} />,
    );
    expect(screen.getByRole("link", { name: "Mette" })).toHaveAttribute("href", "#/p/Mette");
  });
});
