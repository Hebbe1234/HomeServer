import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { setAdminToken } from "../../api/admin";
import { resetAdminToken } from "../adminToken";
import { resetAnswered } from "../answered";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { fakeHub, json, renderWith, settle, type Handler } from "../testHub";
import type { View } from "../types";
import { upkeepCatalog } from "../upkeep/catalog";
import { resetHandled } from "../upkeep/handled";
import { adminCatalog } from "./catalog";
import { showPanel, showPanelPair } from "./panelTestUtil";

const catalog = [...adminCatalog, ...upkeepCatalog];
const meta = (id: string) => catalog.find((m) => m.id === id)!;
const host = (id: string, view: View) => (
  <div data-testid={`${id}-${view}`} key={`${id}-${view}`}>
    <SectionHost meta={meta(id)} view={view} always={false} />
  </div>
);
const show = (...nodes: React.ReactNode[]) => renderWith(catalog, <PageData needsToday={false}>{nodes}</PageData>);
const lines = (testId: string) =>
  Array.from(screen.getByTestId(testId).querySelectorAll(".mini-line")).map((p) => p.textContent);
const posts = (hub: ReturnType<typeof fakeHub>) => hub.mock.calls.filter((c) => c[1]?.method === "POST");
/** A POST that is never answered: the second press comes while the first is on its way. */
const unanswered: ((response: Response) => void)[] = [];
const never: Handler = () => new Promise<Response>((resolve) => unanswered.push(resolve));
const ago = () => new Date(Date.now() - 3 * 86_400_000).toISOString();

beforeAll(async () => {
  await Promise.all(catalog.map((m) => m.load()));
});
beforeEach(() => {
  localStorage.clear();
  resetAdminToken();
  resetAnswered();
  resetHandled();
  setAdminToken("t");
});
// Answered at last, so that no action is still on its way in the next test.
afterEach(async () => {
  unanswered.splice(0).forEach((answer) => answer(json({}, 500)));
  await settle();
  vi.unstubAllGlobals();
});

const wishLog = () =>
  json({
    window_days: 7,
    gaps: [{ kind: "tool", name: "get_x", gaps: 2, last_seen: ago(), counts: {} }],
    silently_broken: [{ name: "get_z", calls: 9, since: ago() }],
  });
const series = (id: string) => ({ series_id: id, name: `S ${id}`, evidence: `S ${id}: quiet` });
const papercut = (id: number) => ({
  id,
  text: `cut ${id}`,
  screen: "day",
  card: "weather",
  device_kind: "tablet",
  events: [],
  created_at: ago(),
});
const engagement = (dead: string[], retired: string[]) =>
  json({
    window_days: 28,
    min_views: 20,
    grace_days: 21,
    cards: [...dead, ...retired].map((card) => ({
      card,
      views: 30,
      actions: 0,
      action_rate: 0,
      first_seen: "2026-10-01",
      protected: false,
      dead: true,
      retired: false,
    })),
    dead,
    retired,
  });
const link = (id: string) => document.querySelector(`a[href="#/x/${id}"]`);

describe("medium views show the point and link to the rest", () => {
  it("idea-autopsy: verdict, reason and how many are unused", async () => {
    const epic = { epic: 2, title: "Dead thing", closed: "x", label: "unused", keys: [{ label: "unused", reason: "2 views" }] };
    await showPanel("idea-autopsy", "medium", { "/autopsy": () => json({ verdicts: [epic] }) });
    expect(await screen.findByText("1 unused")).toBeInTheDocument();
    expect(screen.getByText("unused: 2 views")).toBeInTheDocument();
    expect(link("idea-autopsy")).not.toBeNull();
  });

  it("dead-cards: the retired list with Restore", async () => {
    let retired = ["price-note"];
    await showPanel("dead-cards", "medium", {
      "/ui-engagement": () => engagement([], retired),
      "POST /ui-engagement/price-note/restore": () => {
        retired = [];
        return new Response(null, { status: 204 });
      },
    });
    expect(await screen.findByText("Retired")).toBeInTheDocument();
    expect(link("dead-cards")).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Restore" }));
    await settle();
    expect(screen.queryByText("price-note")).toBeNull();
  });

  it("papercuts: where and how old", async () => {
    await showPanel("papercuts", "medium", { "/papercuts": () => json([papercut(1)]) });
    expect(await screen.findByText("day / weather, tablet, 3 days ago")).toBeInTheDocument();
    expect(link("papercuts")).not.toBeNull();
  });

  it("wish-gaps: counts, and what is silently broken", async () => {
    await showPanel("wish-gaps", "medium", { "/wish-log": wishLog });
    expect(await screen.findByText("2 asked but missing")).toBeInTheDocument();
    expect(screen.getByText(/2 gaps, last seen 3 days ago/)).toBeInTheDocument();
    expect(screen.getByText(/silently broken: never useful in 9 calls/)).toBeInTheDocument();
    expect(link("wish-gaps")).not.toBeNull();
  });

  it("wish-gaps: silently broken is named even when it falls below the first rows", async () => {
    const gaps = Array.from({ length: 6 }, (_, i) => ({ kind: "tool", name: `tool_${i}`, gaps: 1, last_seen: ago(), counts: {} }));
    await showPanel("wish-gaps", "medium", {
      "/wish-log": () => json({ window_days: 7, gaps, silently_broken: [{ name: "get_z", calls: 9, since: ago() }] }),
    });
    expect(await screen.findByText("7 asked but missing, 1 silently broken")).toBeInTheDocument();
  });

  it("dead-series: says that End and Fortnightly file a Todoist task", async () => {
    await showPanel("dead-series", "medium", { "/dead-series": () => json({ candidates: [series("a")] }) });
    expect(await screen.findByText(/Fortnightly and End file a task in Todoist/)).toBeInTheDocument();
    expect(link("dead-series")).not.toBeNull();
  });
});

describe("a confirm in Still true? reaches the ledger's mini and medium", () => {
  it("at once", async () => {
    let due = true;
    const fact = () => ({ key: "a", label: "Home", where: "env", dependents: [], due, last_confirmed_at: null });
    fakeHub({
      "/facts": () => json({ facts: [fact()], due_count: due ? 1 : 0 }),
      "POST /facts/a/confirm": () => {
        due = false;
        return json({});
      },
    });
    await show(host("facts-ledger", "mini"), host("facts-ledger", "medium"), host("facts", "full"));
    expect(lines("facts-ledger-mini")[0]).toBe("1 due for a check");
    fireEvent.click(within(screen.getByTestId("facts-full")).getByRole("button", { name: "Yes" }));
    await settle();
    expect(lines("facts-ledger-mini")[0]).toBe("All confirmed");
    expect(screen.getByTestId("facts-ledger-medium").textContent).toContain("All confirmed");
  });
});

describe("the same button in two copies sends once", () => {
  const twice = async (name: string) => {
    const buttons = screen.getAllByRole("button", { name });
    expect(buttons.length).toBeGreaterThan(1);
    fireEvent.click(buttons[0]!);
    fireEvent.click(buttons[1]!);
    await settle();
  };

  it("unblock-desk (a shared panel store)", async () => {
    const hub = fakeHub({
      "/unblock": () =>
        json({ total: "1", error: null, items: [{ number: 5, title: "x", age_days: 1, minutes: 1, kind: "task", unlocks: [] }] }),
      "POST /unblock/5/done": never,
    });
    await show(host("unblock-desk", "full"), <div key="2">{host("unblock-desk", "full")}</div>);
    for (const button of screen.getAllByRole("button", { name: "Done" })) fireEvent.click(button);
    await twice("Confirm done #5");
    expect(posts(hub)).toHaveLength(1);
  });

  it("dead-series", async () => {
    const { fetched } = await showPanelPair("dead-series", {
      "/dead-series": () => json({ candidates: [series("a")] }),
      "POST /dead-series/a/answer": never,
    });
    await twice("End");
    expect(posts(fetched)).toHaveLength(1);
  });

  it("dead-cards", async () => {
    const { fetched } = await showPanelPair("dead-cards", {
      "/ui-engagement": () => engagement(["fresh"], []),
      "POST /ui-engagement/fresh/retire": never,
    });
    await twice("Retire this");
    expect(posts(fetched)).toHaveLength(1);
  });

  it("papercuts", async () => {
    const { fetched } = await showPanelPair("papercuts", {
      "/papercuts": () => json([papercut(1)]),
      "POST /papercuts/1/dismiss": never,
    });
    await twice("Dismiss");
    expect(posts(fetched)).toHaveLength(1);
  });
});

describe("minis", () => {
  it("field-warnings names a source once", async () => {
    const warning = (text: string) => ({ field: "f", days: 3, baseline: 1, text });
    await showPanel("field-warnings", "mini", {
      "/sources": () =>
        json([{ source: "g", field_warnings: [warning("garmin: a empty"), warning("garmin: b empty"), warning("x: c")] }]),
    });
    expect(await screen.findByText("garmin, x")).toBeInTheDocument();
  });

  it("circle-people says how many are tracked, and nothing that seems to disagree", async () => {
    const entry = { name: "M", last_seen: "2026-10-01", typical_gap_days: 30, count: 4, person_id: null };
    fakeHub({ "/circle": () => json({ people: [entry] }), "/circle/people": () => json([]) });
    await show(host("circle-people", "mini"));
    expect(lines("circle-people-mini")).toEqual(["1 tracked from meetings"]);
  });

  it("pruning-review does not say there is something to review when all is answered", async () => {
    const row = { kind: "source", name: "s", uses: 0, verdict: "keep", reason: "r", answer: "keep" };
    fakeHub({ "/admin/pruning": () => json({ window_days: 90, rows: [row], snapshot: { due: false } }) });
    await show(host("pruning-review", "mini"), host("pruning-review", "medium"));
    expect(lines("pruning-review-mini")).toEqual(["All answered"]);
    expect(screen.getByTestId("pruning-review-medium").textContent).not.toContain("to review");
  });
});

describe("circle-people fields after a save", () => {
  it("follow the hub again", async () => {
    let aliases = ["Pi"];
    const row = () => ({ id: 2, name: "Pia", aliases, muted: false, target_gap_days: null, birthday_id: null });
    fakeHub({
      "/circle": () => json({ people: [] }),
      "/circle/people": () => json([row()]),
      "PATCH /circle/people/2": (_url, init) => {
        aliases = (JSON.parse(init!.body as string) as { aliases?: string[] }).aliases ?? aliases;
        return new Response(null, { status: 204 });
      },
    });
    await show(host("circle-people", "full"), <div key="2" data-testid="b">{host("circle-people", "full")}</div>);
    const [a, b] = screen.getAllByLabelText("Aliases for Pia") as HTMLInputElement[];
    fireEvent.change(a!, { target: { value: "Pi, Pia K, " } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save aliases" })[0]!);
    await settle();
    fireEvent.change(b!, { target: { value: "Pia only" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save aliases" })[1]!);
    await settle();
    expect(a).toHaveValue("Pia only");
  });
});

describe("an answered row is gone although the list cannot be fetched again", () => {
  it.each([
    ["dead-series", "/dead-series", { candidates: [series("a"), series("b")] }, "POST /dead-series/a/answer", "End", "S a: quiet"],
    ["papercuts", "/papercuts", [papercut(1), papercut(2)], "POST /papercuts/1/dismiss", "Dismiss", "cut 1"],
  ] as const)("%s", async (id, path, list, post, button, text) => {
    let answered = false;
    const { fetched } = await showPanelPair(id, {
      [path]: () => (answered ? json({}, 500) : json(list)),
      [post]: () => {
        answered = true;
        return new Response(null, { status: 204 });
      },
    });
    fireEvent.click(screen.getAllByRole("button", { name: button })[0]!);
    await settle();
    expect(fetched.mock.calls.filter((c) => c[0] === path).length).toBeGreaterThan(1);
    expect(screen.queryAllByText(text)).toHaveLength(0);
  });
});
