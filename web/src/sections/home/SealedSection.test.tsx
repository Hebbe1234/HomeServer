import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { resetAnswered } from "../answered";
import { json, settle } from "../testHub";
import { homeCatalog } from "./catalog";
import { lines, openLink, show, showPair } from "./testUtil";

const meta = homeCatalog.find((m) => m.id === "sealed")!;
const NOW = new Date(2026, 11, 29, 12, 0, 0);

beforeAll(() => meta.load());
beforeEach(() => {
  resetAnswered();
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const masked = {
  id: 3,
  label: "Sealed evening", // pencil.py SEALED_LABEL
  date: "2027-01-12",
  reveal_at: new Date(NOW.getTime() + 135 * 60_000).toISOString(),
  status: "sealed",
  alternatives_left: 2,
};
const revealed = {
  ...masked,
  status: "revealed",
  event: {
    title: "Jazz i kælderen",
    kind: null,
    venue: "Musikhuset",
    starts_at: "2027-01-12T20:00:00+01:00",
    ends_at: null,
    url: null,
    price: null,
  },
  travel_seconds: 900,
};
const hub = (sealed: unknown) => ({ "/sealed": () => json({ sealed }) });
const guest = { "/guest-mode": () => json({ active: true, reason: "manual", until: null }) };

describe("sealed section", () => {
  it("mini keeps the masked label and the countdown", async () => {
    await show(meta, "mini", hub(masked));
    expect(screen.getByRole("heading", { name: "Sealed evening" })).toBeInTheDocument();
    expect(lines()).toEqual(["12 Jan · åbnes om 2 t 15 min"]);
    expect(screen.queryByRole("button")).toBeNull();
    expect(openLink()).not.toBeNull();
  });

  it("mini names the unsealed event", async () => {
    await show(meta, "mini", hub(revealed));
    expect(screen.getByRole("heading", { name: "Jazz i kælderen" })).toBeInTheDocument();
    expect(lines()).toEqual(["12 Jan · 20:00 · Musikhuset"]);
  });

  it.each(["mini", "medium", "full"] as const)("%s hides the event from guests", async (view) => {
    await show(meta, view, { ...hub(revealed), ...guest });
    expect(screen.getByRole("heading", { name: "Sealed evening" })).toBeInTheDocument();
    expect(screen.getByText("12 Jan")).toBeInTheDocument();
    expect(screen.queryByText(/Jazz|Musikhuset|åbnes/)).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
    expect(meta.private).toBe(false);
  });

  it.each(["medium", "full"] as const)("%s has the buttons, and acting posts", async (view) => {
    const { fetched } = await show(meta, view, {
      ...hub(masked),
      "POST /sealed/3/reveal": () => json({}),
    });
    expect(screen.getByRole("button", { name: "Byt" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Åbn nu" }));
    await settle();
    expect(fetched.mock.calls.some(([url]) => url === "/sealed/3/reveal")).toBe(true);
  });

  it("unsealing in one copy reaches the other at once", async () => {
    let body: unknown = masked;
    await showPair(meta, {
      "/sealed": () => json({ sealed: body }),
      "POST /sealed/3/reveal": () => ((body = revealed), json({})),
    });
    fireEvent.click(screen.getAllByRole("button", { name: "Åbn nu" })[0]!);
    await settle();
    expect(screen.getAllByRole("heading", { name: "Jazz i kælderen" })).toHaveLength(2);
    const ids = Array.from(document.querySelectorAll("[id]"), (e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("is not relevant without a sealed evening", async () => {
    await show(meta, "full", hub(null));
    expect(document.querySelector('[data-slot="sealed"]')).toBeNull();
  });
});
