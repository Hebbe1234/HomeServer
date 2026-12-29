import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { getAdminToken, setAdminToken } from "../../api/admin";
import { resetAdminToken } from "../adminToken";
import { resetAnswered } from "../answered";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { calls, fakeHub, json, renderWith, settle, type Handler } from "../testHub";
import type { View } from "../types";
import { resetHandled } from "../upkeep/handled";
import { adminCatalog } from "./catalog";

const IDS = [
  "box-pet",
  "facts-ledger",
  "tap-tags",
  "pruning-review",
  "retyped",
  "circle-people",
  "unblock-desk",
  "taste-ledger",
] as const;
const POLL = 15 * 60_000;

const pet = {
  mood: "hungry",
  cause: "hungry: backup 3 days old; also dirty (disk 91% full)",
  meters: [{ name: "fed", ok: false, reason: "backup 3 days old" }],
  as_of: "2026-12-29T10:00:00Z",
  streak: 1,
  longest_streak: 9,
  accessories: [],
};
const fact = (key: string, due: boolean, label = `Fact ${key}`) => ({
  key,
  label,
  where: "env",
  where_detail: "",
  settings: [],
  dependents: ["weather"],
  last_confirmed_at: due ? null : "2026-06-01T10:00:00+00:00",
  due_at: null,
  due,
  values: [],
});
const tag = (id: number, label: string, enabled = true) => ({
  id,
  label,
  action: "log",
  ack_key: null,
  timer_minutes: null,
  enabled,
});
const pruningRow = (name: string, answer: string | null = null) => ({
  kind: "source",
  name,
  uses: 0,
  views: 0,
  actions: 0,
  runs: 60,
  failed_runs: 45,
  rows_stored: 0,
  verdict: "retire",
  reason: "no use",
  answer,
  answered_at: null,
});
const pattern = {
  id: 1,
  count: 3,
  first_seen: "2026-11-20T10:00:00Z",
  last_seen: "2026-12-08T10:00:00Z",
  quotes: ["make it work on the phone too"],
  status: "new",
  draft_text: null,
};
const METTE = {
  name: "Mette",
  last_seen: "2026-10-01",
  typical_gap_days: 35,
  ratio: 1.8,
  count: 5,
  target_gap_days: null,
  person_id: null,
  birthday_id: 7,
};
const PIA_ROW = { id: 2, name: "Pia", aliases: ["Pi"], muted: true, target_gap_days: null, birthday_id: null };
const desk = {
  total: "2 things, about 15 minutes",
  error: null,
  items: [
    { number: 15, title: "Human: decide dark mode", age_days: 2, minutes: 5, kind: "decision", unlocks: [] },
    { number: 12, title: "Human: make a token", age_days: 9, minutes: 10, kind: "task", unlocks: [] },
  ],
};
const taste = {
  themes: [
    { theme: "money", approved: 2, rejected: 1, approval_rate: 2 / 3, sample_size: 3, too_few: false },
  ],
  recent: [
    { issue_number: 2, title: "Money digest", outcome: "rejected", themes: ["money"], days_waited: 3, owner_quote: null, struck: true },
  ],
  refreshed_at: null,
};

function handlers(over: Record<string, Handler> = {}): Record<string, Handler> {
  return {
    "/pet": () => json(pet),
    "/facts": () => json({ facts: [fact("a", true, "Where home is"), fact("b", false)], due_count: 1 }),
    "/admin/tap/tags": () => json({ tags: [tag(1, "Door"), tag(2, "Laundry", false)] }),
    "/admin/pruning": () => json({ window_days: 90, rows: [pruningRow("scrapey")], snapshot: { taken_at: null, due: true } }),
    "/admin/retyped": () => json([pattern]),
    "/admin/retyped/scan": () => json({ scanned_at: "2026-12-28T23:15:00Z" }),
    "/circle": () => json({ people: [METTE] }),
    "/circle/people": () => json([PIA_ROW]),
    "/unblock": () => json(desk),
    "/taste": () => json(taste),
    ...over,
  };
}

const meta = (id: string) => adminCatalog.find((m) => m.id === id)!;
const host = (id: string, view: View, key = `${id}-${view}`, always = false) => (
  <div data-testid={key} key={key}>
    <SectionHost meta={meta(id)} view={view} always={always} />
  </div>
);
const show = (...nodes: React.ReactNode[]) =>
  renderWith(adminCatalog, <PageData needsToday={false}>{nodes}</PageData>);
const lines = (key: string) =>
  Array.from(screen.getByTestId(key).querySelectorAll(".mini-line")).map((p) => p.textContent);

/** Moves the fake clock and lets the answers arrive. */
const later = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });

// The modules are loaded first, so that settle() is enough for a section to appear.
beforeAll(async () => {
  await Promise.all(IDS.map((id) => meta(id).load()));
  await Promise.all([import("../me/CircleSection"), import("../upkeep/FactsSection")]);
});

beforeEach(() => {
  localStorage.clear();
  resetAdminToken();
  resetAnswered();
  resetHandled();
  setAdminToken("tok");
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("catalog entries", () => {
  it("are private, on Admin, and ask for the token only where the hub does", () => {
    for (const id of IDS) expect(meta(id)).toMatchObject({ private: true, area: "admin" });
    expect(IDS.filter((id) => meta(id).needsToken)).toEqual(["tap-tags", "unblock-desk", "taste-ledger"]);
  });

  it("keep the old page's order", () => {
    const ids = adminCatalog.map((m) => m.id);
    expect(ids.filter((id) => (IDS as readonly string[]).includes(id))).toEqual([...IDS]);
  });
});

describe("minis", () => {
  it.each([
    ["box-pet", "The box", ["Hungry", "hungry: backup 3 days old; also dirty (disk 91% full)", "Streak: 1 day"]],
    ["facts-ledger", "What the hub believes", ["1 due for a check", "Most overdue: Where home is"]],
    ["tap-tags", "Tap tags", ["1 on", "1 off"]],
    ["pruning-review", "Pruning review (due)", ["1 to review", "Next: scrapey, suggested retire"]],
    ["retyped", "Retyped", ["1 pattern", "3 times: make it work on the phone too"]],
    ["circle-people", "Circle", ["1 person", "1 tracked from meetings, 1 muted"]],
    ["unblock-desk", "Unblock desk", ["2 waiting on you", "Longest: #12 Human: make a token", "9 days old"]],
    ["taste-ledger", "What I have learned about your taste", ["1 theme", "1 decision struck out"]],
  ])("%s says its status in words, without forms or actions", async (id, title, expected) => {
    fakeHub(handlers());
    await show(host(id, "mini", "m"));
    const mini = screen.getByTestId("m");
    expect(within(mini).getByRole("heading", { name: title })).toBeInTheDocument();
    expect(lines("m")).toEqual(expected);
    expect(mini.querySelector("button, input, select, textarea, svg")).toBeNull();
  });
});

describe("medium and full", () => {
  it.each(IDS)("%s: medium has a heading and a link to the full view", async (id) => {
    fakeHub(handlers());
    await show(host(id, "medium", "m"));
    const medium = screen.getByTestId("m");
    expect(within(medium).getByRole("heading")).toBeInTheDocument();
    expect(medium.querySelector(`a[href="#/x/${id}"]`)).not.toBeNull();
    expect(medium.querySelector("button, input, select, textarea")).toBeNull();
  });

  it.each(IDS)("%s draws nothing when the hub fails", async (id) => {
    fakeHub({});
    await show(host(id, "full", "f"));
    expect(screen.getByTestId("f").textContent).toBe("");
  });

  it.each(IDS)("%s asks again every 15 minutes at most and keeps what it had on a failure", async (id) => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    let failing = false;
    const hub = fakeHub(
      Object.fromEntries(
        Object.entries(handlers()).map(([path, h]) => [path, (u: string) => (failing ? json({}, 500) : h(u))]),
      ),
    );
    await show(host(id, "full", "f"));
    const before = screen.getByTestId("f").textContent;
    expect(before).not.toBe("");
    const asked = hub.mock.calls.length;
    failing = true;
    await later(POLL);
    await settle();
    expect(hub.mock.calls.length).toBeGreaterThan(asked);
    expect(screen.getByTestId("f").textContent).toBe(before);
  });
});

describe("a poll leaves the owner's work alone", () => {
  beforeEach(() => vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] }));

  it("keeps a half-filled tap tag form and the URL shown once", async () => {
    const hub = fakeHub(handlers({ "POST /admin/tap/tags/1/rotate": () => json({ id: 1, token: "N", path: "/tap/1?t=N" }) }));
    await show(host("tap-tags", "full"));
    fireEvent.click(screen.getAllByRole("button", { name: "Rotate token" })[0]!);
    await settle();
    fireEvent.change(screen.getByLabelText("Tag label"), { target: { value: "Hall" } });
    await later(POLL);
    expect(calls(hub, "/admin/tap/tags")).toBe(2);
    expect(screen.getByLabelText("Tag label")).toHaveValue("Hall");
    expect(screen.getByRole("status")).toHaveTextContent("/tap/1?t=N");
  });

  it("keeps an open retyped draft editor", async () => {
    fakeHub(handlers());
    await show(host("retyped", "full"));
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Draft line"), { target: { value: "half typed" } });
    await later(POLL);
    expect(screen.getByLabelText("Draft line")).toHaveValue("half typed");
  });

  it("keeps typed aliases, and takes new ones into an untouched field", async () => {
    let aliases = ["Pi"];
    fakeHub(handlers({ "/circle/people": () => json([{ ...PIA_ROW, aliases }]) }));
    await show(host("circle-people", "full"));
    fireEvent.change(screen.getByLabelText("Aliases for Mette"), { target: { value: "Me" } });
    aliases = ["Pia K"];
    await later(POLL);
    expect(screen.getByLabelText("Aliases for Mette")).toHaveValue("Me");
    expect(screen.getByLabelText("Aliases for Pia")).toHaveValue("Pia K");
  });

  it("keeps an open unblock confirmation", async () => {
    fakeHub(handlers());
    await show(host("unblock-desk", "full"));
    fireEvent.click(screen.getAllByRole("button", { name: "Done" })[0]!);
    await later(POLL);
    expect(screen.getByRole("button", { name: "Confirm done #15" })).toBeInTheDocument();
  });

  it("does not undo an answer with a poll that was sent before it", async () => {
    let release: (r: Response) => void = () => {};
    let asked = 0;
    const review = { window_days: 90, rows: [pruningRow("scrapey")], snapshot: { taken_at: null, due: false } };
    fakeHub(
      handlers({
        "/admin/pruning": () => (++asked === 1 ? json(review) : new Promise<Response>((r) => (release = r))),
        "POST /admin/pruning/source%3Ascrapey": () => new Response(null, { status: 204 }),
      }),
    );
    await show(host("pruning-review", "full"));
    await later(POLL);
    fireEvent.click(screen.getByRole("button", { name: "keep scrapey" }));
    await settle();
    release(json(review));
    await settle();
    expect(screen.getByRole("button", { name: "keep scrapey" })).toHaveAttribute("aria-pressed", "true");
  });
});

describe("an action reaches the other copies", () => {
  it("disables a tag in both", async () => {
    fakeHub(handlers({ "POST /admin/tap/tags/1/enabled": () => json(tag(1, "Door", false)) }));
    await show(host("tap-tags", "full"), host("tap-tags", "mini"));
    fireEvent.click(screen.getByRole("button", { name: "Disable" }));
    await settle();
    expect(lines("tap-tags-mini")).toEqual(["0 on", "2 off"]);
  });

  it("confirms a fact in the ledger and in Still true?", async () => {
    let due = true;
    fakeHub(
      handlers({
        "/facts": () => json({ facts: [fact("a", due)], due_count: due ? 1 : 0 }),
        "POST /facts/a/confirm": () => {
          due = false;
          return json({});
        },
      }),
    );
    const { upkeepCatalog } = await import("../upkeep/catalog");
    const still = upkeepCatalog.find((m) => m.id === "facts")!;
    await show(
      host("facts-ledger", "full"),
      host("facts-ledger", "mini"),
      <div data-testid="still" key="still">
        <SectionHost meta={still} view="mini" always={false} />
      </div>,
    );
    expect(screen.getByTestId("still").textContent).toContain("Fact a");
    await userEvent.click(screen.getByRole("button", { name: "Confirm Fact a" }));
    await settle();
    expect(lines("facts-ledger-mini")).toEqual(["All confirmed", "1 fact tracked"]);
    expect(screen.getByTestId("still").textContent).toBe("");
  });

  it("asks the Circle line on Me again after a change", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-27T12:00:00")); // a Sunday
    const hub = fakeHub(handlers({ "PATCH /circle/people/2": () => new Response(null, { status: 204 }) }));
    const { meCatalog } = await import("../me/catalog");
    const circle = meCatalog.find((m) => m.id === "circle")!;
    await show(host("circle-people", "full"), <SectionHost key="c" meta={circle} view="mini" always={false} />);
    const asked = () => hub.mock.calls.filter(([url]) => url.includes("slots=true")).length;
    const before = asked();
    expect(before).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Unmute Pia" }));
    await settle();
    expect(asked()).toBe(before + 1);
  });

  it("closes an unblock item in both", async () => {
    let items = desk.items;
    fakeHub(
      handlers({
        "/unblock": () => json({ ...desk, items }),
        "POST /unblock/15/done": () => {
          items = desk.items.slice(1);
          return json({ number: 15, state: "closed", board_synced: true });
        },
      }),
    );
    await show(host("unblock-desk", "full"), host("unblock-desk", "mini"));
    fireEvent.click(screen.getAllByRole("button", { name: "Done" })[0]!);
    fireEvent.click(screen.getByRole("button", { name: "Confirm done #15" }));
    await settle();
    expect(lines("unblock-desk-mini")[0]).toBe("1 waiting on you");
  });
});

describe("the admin token", () => {
  it("locks every token panel when the hub refuses it", async () => {
    fakeHub(handlers({ "/admin/tap/tags": () => json({}, 401) }));
    await show(host("tap-tags", "full"), host("taste-ledger", "full"));
    expect(getAdminToken()).toBeNull();
    expect(screen.getAllByRole("link", { name: "Unlock in Admin" })).toHaveLength(2);
  });

  it.each([
    ["unblock-desk", "POST /unblock/15/done", ["Done", "Confirm done #15"]],
    ["taste-ledger", "POST /admin/taste/2/unstrike", ["Restore"]],
    ["tap-tags", "POST /admin/tap/tags/1/enabled", ["Disable"]],
  ])("%s locks when an action is refused", async (id, route, buttons) => {
    fakeHub(handlers({ [route]: () => json({}, 401) }));
    await show(host(id, "full"));
    for (const name of buttons) {
      fireEvent.click(screen.getAllByRole("button", { name })[0]!);
      await settle();
    }
    expect(getAdminToken()).toBeNull();
    expect(screen.getByRole("link", { name: "Unlock in Admin" })).toBeInTheDocument();
  });
});

describe("box pet motion", () => {
  it("has no art in a mini, so nothing moves there", async () => {
    fakeHub(handlers());
    await show(host("box-pet", "mini", "m"), host("box-pet", "full", "f"));
    expect(screen.getByTestId("m").querySelector(".boxpet-art")).toBeNull();
    expect(screen.getByTestId("f").querySelector(".boxpet-art")).not.toBeNull();
  });
});
