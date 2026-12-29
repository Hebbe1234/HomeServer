import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAdminToken, type Idea } from "../../api/admin";
import { LayoutProvider } from "../../hooks/useLayout";
import { resetAdminToken } from "../adminToken";
import { catalog } from "../catalog";
import { LayoutPage } from "../LayoutPage";
import { showSections } from "../showSections";
import { calls as asked, fake, fakeHub, json, settle } from "../testHub";
import AdminRoute from "./AdminRoute";
import { resetIdeas } from "./ideas";

const AdminPage = () => (
  <LayoutProvider catalog={catalog}>
    <AdminRoute />
  </LayoutProvider>
);

/** What every page asks, beside the admin routes: kept out of `calls` and never refused. */
function pageAnswer(url: string, areas?: unknown): Response | null {
  const path = url.split("?")[0];
  if (path === "/guest-mode") return new Response(JSON.stringify({ active: false, reason: null, until: null }));
  if (path === "/ui-events") return new Response("{}");
  if (path !== "/ui/layout") return null;
  const doc = areas && { pages: [{ id: "home", label: "Home", button: true, custom: false }], areas, known: catalog.map((m) => m.id) };
  return new Response(JSON.stringify({ version: doc ? 1 : null, doc: doc ?? null, can_undo: false }));
}

const idea = (number: number, over: Partial<Idea> = {}): Idea => ({
  number,
  title: `Idea ${number}`,
  url: `https://example.test/${number}`,
  labels: [],
  origin: "agent",
  epic: false,
  needs_human: false,
  status: "inbox",
  ...over,
});

const list = () => within(screen.getByRole("list", { name: "All ideas" }));
const findIdea = async (title: string) => within(await screen.findByRole("list", { name: "All ideas" })).findByText(title);

let auditSeq = 0;
let ideas: Idea[];
let calls: { url: string; method: string; body: unknown }[];

function install(failWith?: { status: number; detail: string }, areas?: unknown) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const page = pageAnswer(url, areas);
      if (page) return page;
      const method = init?.method ?? "GET";
      calls.push({ url, method, body: init?.body ? JSON.parse(init.body as string) : undefined });
      if (failWith) return new Response(JSON.stringify({ detail: failWith.detail }), { status: failWith.status });
      if (url === "/admin/ideas") return new Response(JSON.stringify({ ideas }));
      if (url.endsWith("/children"))
        return new Response(
          JSON.stringify({
            epic: 2,
            closed: 1,
            total: 2,
            children: [
              { number: 20, title: "Kid A", url: "u", state: "closed", pr_url: "https://example.test/pr/9" },
              { number: 21, title: "Kid B", url: "u", state: "open", pr_url: null },
            ],
          }),
        );
      if (url === "/admin/undo") return new Response(JSON.stringify({ number: 1, action: "approve", labels: [], board_synced: true }));
      if (url === "/admin/ideas/bulk")
        return new Response(
          JSON.stringify({
            results: [
              { number: 1, ok: true, error: null, result: null },
              { number: 3, ok: false, error: "GitHub request failed", result: null },
            ],
            succeeded: 1,
            failed: 1,
          }),
        );
      return new Response(JSON.stringify({ number: 1, action: "x", labels: [], state: "open", board_synced: true, audit_id: method === "POST" && url.startsWith("/admin/ideas/") ? ++auditSeq : undefined }));
    }),
  );
}

beforeEach(() => {
  localStorage.clear();
  resetAdminToken();
  resetIdeas();
  ideas = [idea(1, { labels: ["idea", "agent-generated"] }), idea(2, { epic: true, origin: "owner", status: "ready" }), idea(3, { needs_human: true, status: "parked" })];
});
afterEach(() => vi.unstubAllGlobals());

describe("AdminPage", () => {
  it("links to the Arrange page", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    expect(await screen.findByRole("link", { name: "Arrange pages" })).toHaveAttribute("href", "#/admin/arrange");
  });

  it("asks for the token when missing and keeps it once entered", async () => {
    install();
    render(<AdminPage />);
    expect(await screen.findByLabelText("Admin token")).toBeInTheDocument();
    expect(calls).toHaveLength(0);
    await userEvent.type(screen.getByLabelText("Admin token"), "tok");
    await userEvent.click(screen.getByRole("button", { name: "Save token" }));
    expect(await findIdea("Idea 1")).toBeInTheDocument();
    expect(localStorage.getItem("homeserver.adminToken")).toBe("tok");
  });

  it("returns to the token form with a clear message when the token is rejected", async () => {
    setAdminToken("bad");
    install({ status: 401, detail: "Invalid or missing admin token" });
    render(<AdminPage />);
    expect(await screen.findByText(/rejected that token/)).toBeInTheDocument();
    expect(localStorage.getItem("homeserver.adminToken")).toBeNull();
  });

  it("keeps a new token when a request sent with the old one is refused late", async () => {
    setAdminToken("old");
    let refuse: (() => void) | undefined;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        pageAnswer(url) ? Promise.resolve(pageAnswer(url) as Response) : url.startsWith("/admin/ideas")
          ? new Promise<Response>((resolve) => (refuse = () => resolve(new Response("{}", { status: 401 }))))
          : Promise.resolve(new Response("{}", { status: 500 })),
      ),
    );
    render(<AdminPage />);
    await waitFor(() => expect(refuse).toBeDefined());
    act(() => setAdminToken("new"));
    await act(async () => refuse?.());
    expect(localStorage.getItem("homeserver.adminToken")).toBe("new");
    expect(screen.queryByLabelText("Admin token")).toBeNull();
    expect(screen.queryByText(/rejected that token/)).toBeNull();
  });

  it("links to the engine room", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    expect(await screen.findByRole("link", { name: "Engine room" })).toHaveAttribute("href", "#/engine");
  });

  it("opens on the review card with the rest folded away under one-line headings", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    const card = await screen.findByRole("region", { name: "Ideas to review" });
    const main = card.closest(".source-page") as HTMLElement;
    const firstSection = main.querySelector("section, details") as HTMLElement;
    expect(firstSection).toBe(card);
    for (const title of ["All ideas", "Add idea", "Undo and token"]) {
      const heading = screen.getByRole("heading", { name: title });
      expect(heading.closest("details")).not.toHaveAttribute("open");
    }
    expect(screen.getByText("3 open")).toBeInTheDocument();
  });

  it("filters the list without reloading", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    await findIdea("Idea 1");
    await userEvent.selectOptions(screen.getByLabelText("Origin"), "owner");
    expect(list().queryByText("Idea 1")).toBeNull();
    expect(list().getByText("Idea 2")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Epic"), "no");
    expect(screen.getByText("No ideas match")).toBeInTheDocument();
  });

  it("runs a row action (screen updates at once, no refetch), and undo reverts it", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    await findIdea("Idea 1");
    const row = list().getByText("Idea 1").closest("li") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/admin/ideas/1/approve" && c.method === "POST")).toBe(true));
    await screen.findByText("Last: approve #1");
    await userEvent.click(screen.getByRole("button", { name: "Undo last" }));
    expect(await screen.findByText("Undid approve on #1")).toBeInTheDocument();
    expect(calls.some((c) => c.url === "/admin/undo")).toBe(true);
  });

  it("rejects with one click: no confirm step and no reason box", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    await findIdea("Idea 1");
    const row = list().getByText("Idea 1").closest("li") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Reject" }));
    expect(screen.queryByRole("button", { name: "Confirm reject" })).toBeNull();
    expect(screen.queryByLabelText("Reason for rejecting")).toBeNull();
    await waitFor(() => expect(calls.some((c) => c.url === "/admin/ideas/1/reject" && c.method === "POST")).toBe(true));
    expect(await screen.findByText("Last: reject #1")).toBeInTheDocument();
  });

  it("sends the chosen reason chip as a structured comment line, optional and one-shot", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    await findIdea("Idea 1");
    const row = list().getByText("Idea 1").closest("li") as HTMLElement;
    const chip = within(row).getByRole("button", { name: "Too creepy" });
    await userEvent.click(chip);
    expect(chip).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(row).getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/admin/ideas/1/reject" && c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.url === "/admin/ideas/1/reject")?.body).toEqual({ comment: "reason: too-creepy" });
  });

  it("sends no comment when no chip is chosen", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    await findIdea("Idea 1");
    const row = list().getByText("Idea 1").closest("li") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/admin/ideas/1/approve" && c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.url === "/admin/ideas/1/approve")?.body).toEqual({});
  });

  it("removes a rejected idea at once, before the server answers", async () => {
    setAdminToken("tok");
    install();
    const base = globalThis.fetch;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) =>
        url === "/admin/ideas/1/reject" ? new Promise<Response>(() => {}) : base(url, init),
      ),
    );
    render(<AdminPage />);
    await findIdea("Idea 1");
    const row = list().getByText("Idea 1").closest("li") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(list().queryByText("Idea 1")).not.toBeInTheDocument());
    expect(list().getByText("Idea 2")).toBeInTheDocument();
  });

  it("shows approve and park at once, before the server answers", async () => {
    setAdminToken("tok");
    install();
    const base = globalThis.fetch;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) =>
        /\/admin\/ideas\/\d+\/park$/.test(url) ? new Promise<Response>(() => {}) : base(url, init),
      ),
    );
    render(<AdminPage />);
    await findIdea("Idea 1");
    const one = () => list().getByText("Idea 1").closest("li") as HTMLElement;
    expect(one()).toHaveTextContent("agent, inbox");
    await userEvent.click(within(one()).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(one()).toHaveTextContent("owner, ready"));
    await screen.findByText("Last: approve #1");
    await userEvent.click(within(one()).getByRole("button", { name: "Park" }));
    await waitFor(() => expect(one()).toHaveTextContent("owner, parked"));
  });

  it("puts the old state back when an approve fails", async () => {
    setAdminToken("tok");
    install();
    const base = globalThis.fetch;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) =>
        url === "/admin/ideas/1/approve"
          ? Promise.resolve(new Response(JSON.stringify({ detail: "GitHub request failed" }), { status: 502 }))
          : base(url, init),
      ),
    );
    render(<AdminPage />);
    await findIdea("Idea 1");
    const one = () => list().getByText("Idea 1").closest("li") as HTMLElement;
    await userEvent.click(within(one()).getByRole("button", { name: "Approve" }));
    expect(await screen.findByText(/GitHub request failed/)).toBeInTheDocument();
    expect(one()).toHaveTextContent("agent, inbox");
  });

  it("shows auto-breakdown on an inbox idea and a click turns it on, the next one off", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    await findIdea("Idea 1");
    const one = () => list().getByText("Idea 1").closest("li") as HTMLElement;
    const btn = () => within(one()).getByRole("button", { name: /Auto-breakdown/ });
    expect(btn()).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(btn());
    await waitFor(() => expect(one()).toHaveTextContent("agent, inbox, auto-breakdown"));
    expect(btn()).toHaveAttribute("aria-pressed", "true");
    await screen.findByText("Last: auto-breakdown #1");
    await userEvent.click(btn());
    await waitFor(() => expect(btn()).toHaveAttribute("aria-pressed", "false"));
    const bodies = calls.filter((c) => c.url === "/admin/ideas/1/auto-breakdown").map((c) => c.body);
    expect(bodies).toEqual([{ enabled: true }, { enabled: false }]);
  });

  it("ignores more clicks on an idea while its action is still running", async () => {
    setAdminToken("tok");
    install();
    const base = globalThis.fetch;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) =>
        url === "/admin/ideas/1/auto-breakdown"
          ? new Promise<Response>(() => calls.push({ url, method: "POST", body: undefined }))
          : base(url, init),
      ),
    );
    render(<AdminPage />);
    await findIdea("Idea 1");
    const one = () => list().getByText("Idea 1").closest("li") as HTMLElement;
    const btn = () => within(one()).getByRole("button", { name: /Auto-breakdown/ });
    await userEvent.click(btn());
    await waitFor(() => expect(btn()).toBeDisabled());
    await userEvent.click(btn());
    await userEvent.click(btn());
    expect(calls.filter((c) => c.url === "/admin/ideas/1/auto-breakdown")).toHaveLength(1);
  });

  it("does not reload the list after an action finishes (the screen is already right)", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    await findIdea("Idea 1");
    const one = () => list().getByText("Idea 1").closest("li") as HTMLElement;
    await userEvent.click(within(one()).getByRole("button", { name: "Approve" }));
    await screen.findByText("Last: approve #1");
    expect(one()).toHaveTextContent("owner, ready"); // the stub list still says inbox
    expect(calls.filter((c) => c.url === "/admin/ideas")).toHaveLength(1);
  });

  it("shows undo as pending at once", async () => {
    setAdminToken("tok");
    install();
    const base = globalThis.fetch;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => (url === "/admin/undo" ? new Promise<Response>(() => {}) : base(url, init))),
    );
    render(<AdminPage />);
    await findIdea("Idea 1");
    const row = list().getByText("Idea 1").closest("li") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Approve" }));
    await screen.findByText("Last: approve #1");
    await userEvent.click(screen.getByRole("button", { name: "Undo last" }));
    expect(await screen.findByText("Undoing…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Undo last" })).toBeDisabled();
  });

  it("does not reload the list after a reject, so the idea cannot flash back", async () => {
    setAdminToken("tok");
    install(); // the stub keeps returning idea 1, as a not-yet-updated server would
    render(<AdminPage />);
    await findIdea("Idea 1");
    const row = list().getByText("Idea 1").closest("li") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Reject" }));
    await screen.findByText("Last: reject #1");
    expect(list().queryByText("Idea 1")).not.toBeInTheDocument();
    expect(calls.filter((c) => c.url === "/admin/ideas")).toHaveLength(1);
  });

  it("rejecting five in a row never brings them back, even when the list is stale", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      setAdminToken("tok");
      ideas = [1, 2, 3, 4, 5].map((n) => idea(n, { labels: ["idea"] }));
      install(); // the stub keeps listing all five: GitHub has not caught up yet
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      render(<AdminPage />);
      await findIdea("Idea 1");
      for (const n of [1, 2, 3, 4, 5]) {
        const row = list().getByText(`Idea ${n}`).closest("li") as HTMLElement;
        await user.click(within(row).getByRole("button", { name: "Reject" }));
      }
      await act(async () => {
        await vi.advanceTimersByTimeAsync(60_000); // the poll fires and gets the stale list
      });
      expect(calls.filter((c) => c.url === "/admin/ideas").length).toBeGreaterThan(1);
      for (const n of [1, 2, 3, 4, 5]) expect(list().queryByText(`Idea ${n}`)).not.toBeInTheDocument();
      ideas = []; // GitHub has caught up
      await act(async () => {
        await vi.advanceTimersByTimeAsync(60_000);
      });
      for (const n of [1, 2, 3, 4, 5]) expect(list().queryByText(`Idea ${n}`)).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("the review card approves with auto-breakdown forced on, even for an idea that already has it", async () => {
    setAdminToken("tok");
    ideas = [idea(1, { labels: ["idea", "agent-generated", "auto-breakdown"] })];
    install();
    render(<AdminPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Approve + breakdown" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/admin/ideas/1/auto-breakdown")).toBe(true));
    const post = calls.filter((c) => c.method === "POST").map((c) => `${c.url} ${JSON.stringify(c.body)}`);
    expect(post).toEqual(['/admin/ideas/1/approve {}', '/admin/ideas/1/auto-breakdown {"enabled":true}']);
  });

  it("the review card keeps the idea and shows the error when the breakdown step fails", async () => {
    setAdminToken("tok");
    install();
    const base = globalThis.fetch;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) =>
        url.endsWith("/auto-breakdown")
          ? Promise.resolve(new Response(JSON.stringify({ detail: "GitHub request failed" }), { status: 502 }))
          : base(url, init),
      ),
    );
    render(<AdminPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Approve + breakdown" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Approved #1, but auto-breakdown failed. Press Approve to retry.",
    );
    expect(screen.getByRole("link", { name: "Idea 1" })).toBeInTheDocument();
  });

  describe("review card decisions in a row", () => {
    const posts = () => calls.filter((c) => c.method === "POST").map((c) => c.url);

    it("sends them one after another, so an approve's two steps stay together", async () => {
      setAdminToken("tok");
      ideas = [1, 2, 3].map((n) => idea(n, { labels: ["idea", "agent-generated"] }));
      install();
      const base = globalThis.fetch;
      vi.stubGlobal(
        "fetch",
        vi.fn(async (url: string, init?: RequestInit) => {
          if (url === "/admin/ideas/1/approve") await new Promise((r) => setTimeout(r, 40));
          return base(url, init);
        }),
      );
      render(<AdminPage />);
      await screen.findByRole("button", { name: "Approve + breakdown" });
      await userEvent.keyboard("a");
      await userEvent.keyboard("r");
      await waitFor(() => expect(posts()).toHaveLength(3));
      expect(posts()).toEqual(["/admin/ideas/1/approve", "/admin/ideas/1/auto-breakdown", "/admin/ideas/2/reject"]);
    });

    it("keeps the other rejects hidden when one decision is undone", async () => {
      setAdminToken("tok");
      ideas = [1, 2].map((n) => idea(n, { labels: ["idea", "agent-generated"] }));
      install(); // the list stays stale: it keeps returning both ideas
      const base = globalThis.fetch;
      vi.stubGlobal(
        "fetch",
        vi.fn(async (url: string, init?: RequestInit) =>
          url === "/admin/undo"
            ? new Response(JSON.stringify({ number: 2, action: "reject", labels: ["idea"], board_synced: true }))
            : base(url, init),
        ),
      );
      render(<AdminPage />);
      await screen.findByRole("button", { name: "Approve + breakdown" });
      await userEvent.keyboard("r");
      await userEvent.keyboard("r");
      await screen.findByText(/Rejected #2/);
      await userEvent.click(screen.getByRole("button", { name: "Undo" }));
      await waitFor(() => expect(calls.filter((c) => c.url === "/admin/ideas").length).toBeGreaterThan(1));
      expect(list().queryByText("Idea 2")).toBeInTheDocument();
      expect(list().queryByText("Idea 1")).not.toBeInTheDocument(); // still decided; the stale list must not bring it back
    });

    it("puts back only the idea whose decision failed, not later successes", async () => {
      setAdminToken("tok");
      ideas = [1, 2].map((n) => idea(n, { labels: ["idea", "agent-generated"] }));
      install();
      const base = globalThis.fetch;
      let failFirst: () => void = () => {};
      vi.stubGlobal(
        "fetch",
        vi.fn((url: string, init?: RequestInit) =>
          url === "/admin/ideas/1/reject"
            ? new Promise<Response>((resolve) => {
                failFirst = () => resolve(new Response(JSON.stringify({ detail: "GitHub request failed" }), { status: 502 }));
              })
            : base(url, init),
        ),
      );
      render(<AdminPage />);
      await screen.findByRole("button", { name: "Approve + breakdown" });
      await userEvent.keyboard("r"); // #1: pending
      await userEvent.keyboard("r"); // #2: decided too
      await waitFor(() => expect(list().queryByText("Idea 2")).not.toBeInTheDocument());
      failFirst();
      await waitFor(() => expect(list().getByText("Idea 1")).toBeInTheDocument());
      expect(list().queryByText("Idea 2")).not.toBeInTheDocument();
    });

    it("undoes a card decision by naming its audit rows, newest first", async () => {
      setAdminToken("tok");
      ideas = [idea(1, { labels: ["idea", "agent-generated"] })];
      auditSeq = 40;
      install();
      render(<AdminPage />);
      await userEvent.click(await screen.findByRole("button", { name: "Approve + breakdown" }));
      await userEvent.click(await screen.findByRole("button", { name: "Undo" }));
      await waitFor(() => expect(calls.filter((c) => c.url === "/admin/undo")).toHaveLength(2));
      expect(calls.filter((c) => c.url === "/admin/undo").map((c) => c.body)).toEqual([{ audit_id: 42 }, { audit_id: 41 }]);
    });

    it("shows the server's refusal when the issue changed since, and reloads the list", async () => {
      setAdminToken("tok");
      ideas = [idea(1, { labels: ["idea", "agent-generated"] })];
      install();
      const base = globalThis.fetch;
      vi.stubGlobal(
        "fetch",
        vi.fn(async (url: string, init?: RequestInit) =>
          url === "/admin/undo"
            ? new Response(JSON.stringify({ detail: "#1 changed since; nothing was undone" }), { status: 409 })
            : base(url, init),
        ),
      );
      render(<AdminPage />);
      await userEvent.click(within(await screen.findByRole("region", { name: "Ideas to review" })).getByRole("button", { name: "Park" }));
      await userEvent.click(await screen.findByRole("button", { name: "Undo" }));
      expect(await screen.findByRole("alert")).toHaveTextContent("changed since");
      await waitFor(() => expect(calls.filter((c) => c.url === "/admin/ideas").length).toBeGreaterThan(1));
    });

    it("retrying a half-failed approve runs only the breakdown step, and Undo names every row", async () => {
      setAdminToken("tok");
      ideas = [idea(1, { labels: ["idea", "agent-generated"] })];
      auditSeq = 60;
      install();
      const base = globalThis.fetch;
      let breakdownCalls = 0;
      vi.stubGlobal(
        "fetch",
        vi.fn(async (url: string, init?: RequestInit) =>
          url === "/admin/ideas/1/auto-breakdown" && breakdownCalls++ === 0
            ? new Response(JSON.stringify({ detail: "GitHub request failed" }), { status: 502 })
            : base(url, init),
        ),
      );
      render(<AdminPage />);
      const approve = async () => userEvent.click(await screen.findByRole("button", { name: "Approve + breakdown" }));
      await approve();
      expect(await screen.findByRole("alert")).toHaveTextContent("auto-breakdown failed");
      await approve();
      await userEvent.click(await screen.findByRole("button", { name: "Undo" }));
      await waitFor(() => expect(calls.filter((c) => c.url === "/admin/undo")).toHaveLength(2));
      const posts = calls.filter((c) => c.method === "POST" && c.url.startsWith("/admin/ideas/1/")).map((c) => c.url);
      // The failed first breakdown is answered by the test's own stub, so it is not recorded; what matters is that
      // there is exactly one approve (a second one would make Undo leave the idea approved).
      expect(posts).toEqual(["/admin/ideas/1/approve", "/admin/ideas/1/auto-breakdown"]);
      expect(calls.filter((c) => c.url === "/admin/undo").map((c) => c.body)).toEqual([{ audit_id: 62 }, { audit_id: 61 }]);
    });

    it("leaves the Undo last button alone: the card's own Undo owns card decisions", async () => {
      setAdminToken("tok");
      ideas = [idea(1, { labels: ["idea", "agent-generated"] })];
      install();
      render(<AdminPage />);
      await userEvent.click(await screen.findByRole("button", { name: "Approve + breakdown" }));
      await screen.findByText(/Approved #1/);
      expect(screen.getByRole("button", { name: "Undo last" })).toBeDisabled();
    });
  });

  it("brings a rejected idea back when the reject fails", async () => {
    setAdminToken("tok");
    install();
    const base = globalThis.fetch;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) =>
        url === "/admin/ideas/1/reject"
          ? Promise.resolve(new Response(JSON.stringify({ detail: "GitHub request failed" }), { status: 502 }))
          : base(url, init),
      ),
    );
    render(<AdminPage />);
    await findIdea("Idea 1");
    const row = list().getByText("Idea 1").closest("li") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Reject" }));
    expect(await screen.findByText(/GitHub request failed/)).toBeInTheDocument();
    expect(await findIdea("Idea 1")).toBeInTheDocument();
  });

  it("bulk acts on the selection and shows per-item errors inline", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    await findIdea("Idea 1");
    await userEvent.click(screen.getByLabelText("Select #1"));
    await userEvent.click(screen.getByLabelText("Select #3"));
    expect(screen.getByText("2 selected")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Park selected" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("#3: GitHub request failed");
    expect(calls.find((c) => c.url === "/admin/ideas/bulk")?.body).toEqual({
      numbers: [1, 3],
      action: "park",
      enabled: true,
    });
    expect(screen.queryByText("2 selected")).toBeNull();
  });

  it("expands an epic to its children with PR links", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    await findIdea("Idea 2");
    await userEvent.click(screen.getByRole("button", { name: "Children" }));
    expect(await screen.findByText("Kid A")).toBeInTheDocument();
    expect(screen.getByText("1 of 2 done")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "PR" })).toHaveAttribute("href", "https://example.test/pr/9");
  });

  it("edits and adds ideas", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    await findIdea("Idea 1");
    const row = list().getByText("Idea 1").closest("li") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Edit" }));
    await userEvent.clear(screen.getByLabelText("Title for #1"));
    await userEvent.type(screen.getByLabelText("Title for #1"), "Renamed");
    await userEvent.click(screen.getByRole("button", { name: "Save edit" }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ title: "Renamed", epic: false, needs_human: false }),
    );
    await userEvent.type(screen.getByLabelText("New idea title"), "Fresh");
    await userEvent.click(screen.getByRole("button", { name: "Add idea" }));
    await waitFor(() =>
      expect(calls.find((c) => c.url === "/admin/ideas" && c.method === "POST")?.body).toEqual({
        title: "Fresh",
        body: "",
        auto_breakdown: false,
      }),
    );
  });
});

describe("AdminPage box pet", () => {
  it("shows the large pet card with meters and streak", async () => {
    setAdminToken("tok");
    install();
    const base = fetch as unknown as (url: string, init?: RequestInit) => Promise<Response>;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) =>
        url === "/pet"
          ? new Response(
              JSON.stringify({
                mood: "happy",
                cause: null,
                meters: [{ name: "fed", ok: true, reason: null }],
                as_of: "2026-12-11T10:00:00Z",
                streak: 8,
                longest_streak: 12,
                accessories: ["scarf", "hat"],
              }),
            )
          : base(url, init),
      ),
    );
    render(<AdminPage />);
    expect(await screen.findByText(/Streak: 8 days \(longest 12\), wearing scarf, hat/)).toBeInTheDocument();
    expect(screen.getByText("Fed: ok")).toBeInTheDocument();
  });
});

describe("admin sections in several places", () => {
  const posts = () => calls.filter((c) => c.method === "POST").map((c) => c.url);
  const cards = () => screen.getAllByRole("region", { name: "Ideas to review" });
  const agentIdeas = (numbers: number[]) => numbers.map((n) => idea(n, { labels: ["idea", "agent-generated"] }));

  it("one decision reaches the hub once with two copies", async () => {
    setAdminToken("tok");
    ideas = agentIdeas([1, 2]);
    auditSeq = 70;
    install();
    await showSections(catalog, ["idea-review", "idea-review"]);
    const [first, second] = cards() as [HTMLElement, HTMLElement];
    const approve = (card: HTMLElement) => within(card).getByRole("button", { name: "Approve + breakdown" });
    const [a, b] = [approve(first), approve(second)];
    act(() => {
      a.click(); // a double tap across the copies, before either is drawn again
      b.click();
    });
    await waitFor(() => expect(within(second).getByText(/Approved #1/)).toBeInTheDocument());
    expect(within(first).getByText(/Approved #1/)).toBeInTheDocument();
    expect(within(second).getByRole("link", { name: "Idea 2" })).toBeInTheDocument();
    expect(posts()).toEqual(["/admin/ideas/1/approve", "/admin/ideas/1/auto-breakdown"]);
    await userEvent.click(within(second).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(calls.filter((c) => c.url === "/admin/undo")).toHaveLength(2));
    expect(calls.filter((c) => c.url === "/admin/undo").map((c) => c.body)).toEqual([{ audit_id: 72 }, { audit_id: 71 }]);
    expect(within(first).queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("every copy's Undo names the latest decision, and reverses that one", async () => {
    setAdminToken("tok");
    ideas = agentIdeas([1, 2, 3]);
    auditSeq = 80;
    install();
    await showSections(catalog, ["idea-review", "idea-review"]);
    const [first, second] = cards() as [HTMLElement, HTMLElement];
    await userEvent.click(within(first).getByRole("button", { name: "Reject" }));
    await within(second).findByText(/Rejected #1/);
    await userEvent.click(within(second).getByRole("button", { name: "Park" }));
    await within(first).findByText(/Parked #2/);
    expect(within(first).getByRole("link", { name: "Idea 3" })).toBeInTheDocument();
    await userEvent.click(within(first).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(calls.filter((c) => c.url === "/admin/undo")).toHaveLength(1));
    expect(calls.find((c) => c.url === "/admin/undo")?.body).toEqual({ audit_id: 82 });
  });

  it("a row approve in two copies of the list reaches the hub once, and so does Undo last", async () => {
    setAdminToken("tok");
    install();
    await showSections(catalog, ["idea-list", "idea-list", "admin-token", "admin-token"]);
    const lists = screen.getAllByRole("list", { name: "All ideas" });
    const [a, b] = lists.map((l) => within(within(l).getByText("Idea 1").closest("li") as HTMLElement).getByRole("button", { name: "Approve" }));
    act(() => {
      a!.click();
      b!.click();
    });
    await waitFor(() => expect(screen.getAllByText("Last: approve #1")).toHaveLength(2));
    expect(posts()).toEqual(["/admin/ideas/1/approve"]);
    const [u, v] = screen.getAllByRole("button", { name: "Undo last" });
    act(() => {
      u!.click();
      v!.click();
    });
    expect(await screen.findByText("Undid approve on #1")).toBeInTheDocument(); // drawn once
    expect(posts()).toEqual(["/admin/ideas/1/approve", "/admin/undo"]);
    expect(calls.filter((c) => c.url === "/admin/ideas")).toHaveLength(1); // one shared poll
  });

  it("a selection made before another copy acted is dropped, so bulk cannot send it again", async () => {
    setAdminToken("tok");
    install();
    await showSections(catalog, ["idea-list", "idea-list"]);
    const [a, b] = screen.getAllByRole("list", { name: "All ideas" }) as [HTMLElement, HTMLElement];
    await userEvent.click(within(b).getByLabelText("Select #1"));
    expect(screen.getByText("1 selected")).toBeInTheDocument();
    await userEvent.click(within(within(a).getByText("Idea 1").closest("li") as HTMLElement).getByRole("button", { name: "Approve" }));
    expect(screen.queryByText("1 selected")).toBeNull();
  });

  it("keys do nothing when the review card is on another page", async () => {
    setAdminToken("tok");
    install(undefined, { home: [{ section: "idea-review", always: false, placed: true }] });
    render(
      <LayoutProvider catalog={catalog}>
        <LayoutPage id="home" />
      </LayoutProvider>,
    );
    await screen.findByRole("button", { name: "Approve + breakdown" });
    for (const key of ["a", "r", "p"]) await userEvent.keyboard(key);
    expect(posts()).toEqual([]);
    expect(screen.queryByText("(A)")).toBeNull();
    expect(screen.queryByText("(R)")).toBeNull();
    expect(screen.queryByText("(P)")).toBeNull();
  });

  it("shows the key hints on the Admin page", async () => {
    setAdminToken("tok");
    install();
    render(<AdminPage />);
    await screen.findByRole("button", { name: "Approve + breakdown" });
    expect(screen.getByText("(A)")).toBeInTheDocument();
    expect(screen.getByText("(P)")).toBeInTheDocument();
    expect(screen.getByText("(R)")).toBeInTheDocument();
  });

  it("forgetting the token clears the list everywhere", async () => {
    setAdminToken("tok");
    install();
    await showSections(catalog, ["idea-list", "idea-list", "idea-review", "admin-token"]);
    const [a] = screen.getAllByRole("list", { name: "All ideas" }) as [HTMLElement];
    await userEvent.click(within(within(a).getByText("Idea 1").closest("li") as HTMLElement).getByRole("button", { name: "Approve" }));
    await screen.findByText("Last: approve #1");
    await userEvent.click(within(within(a).getByText("Idea 3").closest("li") as HTMLElement).getByRole("button", { name: "Reject" }));
    await screen.findByText("Last: reject #3");
    await userEvent.click(screen.getByRole("button", { name: "Forget token" }));
    expect(screen.getAllByRole("link", { name: "Unlock in Admin" })).toHaveLength(4);
    expect(screen.queryByText("Idea 1")).toBeNull();
    ideas = [idea(3), idea(9)]; // #3 is open again: the guard on it went with the token
    const before = calls.length;
    act(() => setAdminToken("other"));
    await waitFor(() => expect(screen.getAllByRole("list", { name: "All ideas" })).toHaveLength(2));
    expect((await screen.findAllByText("Idea 9")).length).toBeGreaterThan(0);
    expect(screen.queryByText("Idea 1")).toBeNull();
    expect(screen.getAllByText("Idea 3").length).toBeGreaterThan(0);
    expect(screen.queryByText("Last: reject #3")).toBeNull();
    expect(calls.slice(before).filter((c) => c.url === "/admin/ideas")).toHaveLength(1);
  });

  it("a rejected token locks every admin section and clears the ideas", async () => {
    setAdminToken("bad");
    install({ status: 401, detail: "no" });
    await showSections(catalog, ["idea-review", "idea-list", "admin-token"]);
    expect(await screen.findAllByRole("link", { name: "Unlock in Admin" })).toHaveLength(3);
    expect(localStorage.getItem("homeserver.adminToken")).toBeNull();
    expect(calls).toHaveLength(1);
  });

  describe("minis", () => {
    const mini = async (ids: string[]) => {
      await showSections(catalog, ids, { view: "mini", always: true });
    };

    it("says how many wait and names the oldest, cut, with no button", async () => {
      setAdminToken("tok");
      const long = "Show the household's electricity price for tomorrow beside the dishwasher reminder on the front page";
      ideas = [idea(1, { created_at: "2026-12-20T10:00:00Z" }), idea(2, { created_at: "2026-12-01T10:00:00Z", title: long })];
      install();
      await mini(["idea-review"]);
      expect(screen.getByText("2 ideas to decide")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Show the household's electricity price for tomorrow beside t…" })).toHaveAttribute("href", "#/x/idea-review");
      expect(screen.queryByRole("button")).toBeNull();
    });

    it("is right for one and for none", async () => {
      setAdminToken("tok");
      ideas = [idea(1)];
      install();
      await mini(["idea-review", "idea-list"]);
      expect(screen.getByText("1 idea to decide")).toBeInTheDocument();
      expect(screen.getByText("1 idea open")).toBeInTheDocument();
    });

    it("says when there is nothing", async () => {
      setAdminToken("tok");
      ideas = [];
      install();
      await mini(["idea-review", "idea-list", "idea-add", "admin-token", "admin-more"]);
      expect(screen.getByText("No ideas waiting")).toBeInTheDocument();
      expect(screen.getByText("0 ideas open")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Write a new idea" })).toHaveAttribute("href", "#/x/idea-add");
      expect(screen.getByText("Nothing to undo")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Undo and token" })).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Standing orders" })).toBeInTheDocument();
      expect(screen.queryByRole("button")).toBeNull();
    });

    it("says when the list cannot be loaded", async () => {
      setAdminToken("tok");
      install({ status: 502, detail: "GitHub request failed" });
      await mini(["idea-review", "idea-list"]);
      expect(screen.getByText("Could not load ideas", { selector: "[aria-label='All ideas'] p" })).toBeInTheDocument();
      expect(screen.getAllByText("Could not load ideas")).toHaveLength(2);
    });
  });

  it("medium review has a heading and buttons but no key hints", async () => {
    setAdminToken("tok");
    install();
    await showSections(catalog, ["idea-review"], { view: "medium" });
    expect(screen.getByRole("heading", { name: "Ideas to review" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Park" })).toBeInTheDocument();
    expect(screen.queryByText("(A)")).toBeNull();
  });
});

describe("answers that outlive a visit, and Undo by name", () => {
  const posts = () => calls.filter((c) => c.method === "POST").map((c) => c.url);
  const undos = () => calls.filter((c) => c.url === "/admin/undo").map((c) => c.body);
  const cards = () => screen.getAllByRole("region", { name: "Ideas to review" });
  const agentIdeas = (numbers: number[]) => numbers.map((n) => idea(n, { labels: ["idea", "agent-generated"] }));
  const row = (n: number) => within(list().getByText(`Idea ${n}`).closest("li") as HTMLElement);
  const card = () => within(screen.getByRole("region", { name: "Ideas to review" }));
  const failure = (detail: string, status = 502) => new Response(JSON.stringify({ detail }), { status });

  /** Holds every request to `url` until released, with the given answer or the stub's own. */
  function hold(url: string) {
    const base = globalThis.fetch;
    const waiting: ((response?: Response) => void)[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((u: string, init?: RequestInit) =>
        u === url
          ? new Promise<Response>((resolve) => waiting.push((r) => resolve(r ?? base(u, init))))
          : base(u, init),
      ),
    );
    return async (response?: Response) => {
      await waitFor(() => expect(waiting.length).toBeGreaterThan(0));
      await act(async () => waiting.shift()?.(response));
      await settle();
    };
  }
  const visit = () => showSections(catalog, ["idea-review", "idea-list", "admin-token"]);

  beforeEach(() => {
    ideas = agentIdeas([1, 2, 3]);
    setAdminToken("tok");
    install();
  });

  it("an answer that arrives after leaving offers no Undo on the next visit", async () => {
    const answerRow = hold("/admin/ideas/1/park");
    const answerReject = hold("/admin/ideas/2/reject");
    const first = await visit();
    await userEvent.click(row(1).getByRole("button", { name: "Park" }));
    expect(card().getByRole("button", { name: "Park" })).toBeDisabled(); // the card shows #1, on its way
    first.unmount();
    const second = await visit();
    await answerRow();
    expect(screen.getByText("nothing to undo")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Undo last" })).toBeDisabled();
    await userEvent.click(row(2).getByRole("button", { name: "Reject" }));
    second.unmount();
    await visit();
    await answerReject();
    expect(screen.getByText("nothing to undo")).toBeInTheDocument();
    expect(card().queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("a card decision that lands after leaving leaves no card Undo", async () => {
    const answer = hold("/admin/ideas/1/reject");
    const first = await visit();
    await userEvent.click(card().getByRole("button", { name: "Reject" }));
    first.unmount();
    await visit();
    await answer();
    expect(card().queryByRole("button", { name: "Undo" })).toBeNull();
    expect(screen.queryByText(/Rejected #1/)).toBeNull();
  });

  it("still sends a queued decision after leaving, and names the idea that failed", async () => {
    const one = hold("/admin/ideas/1/reject");
    const two = hold("/admin/ideas/2/reject");
    const first = await visit();
    await userEvent.click(card().getByRole("button", { name: "Reject" }));
    await userEvent.click(card().getByRole("button", { name: "Reject" }));
    first.unmount();
    await one();
    await visit();
    await two(failure("the hub answered HTTP 502"));
    expect(posts()).toEqual(["/admin/ideas/1/reject"]); // #2 was answered by the hold, not the stub
    expect(card().getByRole("alert")).toHaveTextContent("#2: the hub answered HTTP 502");
  });

  it("shows a decision still on its way as Sending, with the buttons off", async () => {
    const answer = hold("/admin/ideas/1/approve");
    const first = await visit();
    await userEvent.click(card().getByRole("button", { name: "Approve + breakdown" }));
    first.unmount();
    await visit();
    expect(card().getByRole("link", { name: "Idea 1" })).toBeInTheDocument();
    expect(card().getByText("Sending…")).toBeInTheDocument();
    for (const name of ["Approve + breakdown", "Park", "Reject"]) expect(card().getByRole("button", { name })).toBeDisabled();
    await answer();
    expect(screen.queryByText("Sending…")).toBeNull();
  });

  it("a row action that fails after leaving reloads instead of bringing the old list back", async () => {
    const answer = hold("/admin/ideas/1/reject");
    const first = await visit();
    await userEvent.click(row(1).getByRole("button", { name: "Reject" }));
    first.unmount();
    ideas = agentIdeas([1, 4]); // the hub's list has moved on
    await visit();
    const before = calls.filter((c) => c.url === "/admin/ideas").length;
    await answer(failure("GitHub request failed"));
    expect(calls.filter((c) => c.url === "/admin/ideas").length).toBe(before + 1);
    expect(list().queryByText("Idea 2")).toBeNull();
    expect(list().getByText("Idea 1")).toBeInTheDocument();
    expect(list().getByText("Idea 4")).toBeInTheDocument();
    expect(screen.getByText("#1: GitHub request failed")).toBeInTheDocument();
  });

  it("retries a half-failed approve from the second card with one approve row", async () => {
    const breakdown = hold("/admin/ideas/1/auto-breakdown");
    await showSections(catalog, ["idea-review", "idea-review"]);
    const [a, b] = cards() as [HTMLElement, HTMLElement];
    await userEvent.click(within(a).getByRole("button", { name: "Approve + breakdown" }));
    await breakdown(failure("GitHub request failed"));
    await userEvent.click(within(b).getByRole("button", { name: "Approve + breakdown" }));
    await breakdown();
    expect(posts()).toEqual(["/admin/ideas/1/approve", "/admin/ideas/1/auto-breakdown"]);
  });

  it("keeps the half-done approve when the token is rejected in the middle of the chain", async () => {
    const approve = hold("/admin/ideas/1/approve");
    const park = hold("/admin/ideas/3/park");
    await visit();
    await userEvent.click(card().getByRole("button", { name: "Approve + breakdown" }));
    await userEvent.click(card().getByRole("button", { name: "Reject" })); // #2 queues behind #1
    await userEvent.click(row(3).getByRole("button", { name: "Park" }));
    await park(failure("no", 401));
    expect(screen.getAllByRole("link", { name: "Unlock in Admin" })).toHaveLength(3);
    await approve();
    expect(posts()).toEqual(["/admin/ideas/1/approve"]); // neither the breakdown nor #2 went out
    act(() => setAdminToken("new"));
    await settle();
    expect(card().queryByRole("alert")).toBeNull();
    await userEvent.click(await screen.findByRole("button", { name: "Approve + breakdown" }));
    await waitFor(() => expect(posts()).toContain("/admin/ideas/1/auto-breakdown"));
    expect(posts()).toEqual(["/admin/ideas/1/approve", "/admin/ideas/1/auto-breakdown"]);
  });

  it("Undo last names the row it reverses", async () => {
    auditSeq = 90;
    await visit();
    await userEvent.click(row(1).getByRole("button", { name: "Park" }));
    await screen.findByText("Last: park #1");
    await userEvent.click(screen.getByRole("button", { name: "Undo last" }));
    await screen.findByText(/^Undid /);
    expect(undos()).toEqual([{ audit_id: 91 }]);
  });

  describe("an approve that lands on a later visit", () => {
    const approvedOnce = () => expect(posts().filter((u) => u.endsWith("/approve"))).toHaveLength(1);

    it("shows on the new list at once and stays busy until the reload has answered", async () => {
      const approve = hold("/admin/ideas/1/approve");
      const first = await visit();
      await userEvent.click(row(1).getByRole("button", { name: "Approve" }));
      first.unmount();
      await visit(); // this list was loaded before the write, and still says inbox
      const reload = hold("/admin/ideas");
      await approve();
      expect(list().getByText("Idea 1").closest("li")).toHaveTextContent("owner, ready");
      expect(row(1).getByRole("button", { name: "Approve" })).toBeDisabled();
      ideas = [idea(1, { origin: "owner", status: "ready" }), ...agentIdeas([2, 3])];
      await reload();
      expect(row(1).getByRole("button", { name: "Approve" })).toBeEnabled();
      approvedOnce();
    });

    it("leaves the card's queue at once", async () => {
      const approve = hold("/admin/ideas/1/approve");
      const first = await visit();
      await userEvent.click(card().getByRole("button", { name: "Approve + breakdown" }));
      first.unmount();
      await visit();
      hold("/admin/ideas");
      await approve();
      expect(card().getByRole("link", { name: "Idea 2" })).toBeInTheDocument();
      approvedOnce();
    });

    it("is not left busy when everyone leaves before the reload answers", async () => {
      const approve = hold("/admin/ideas/1/approve");
      const first = await visit();
      await userEvent.click(row(1).getByRole("button", { name: "Approve" }));
      first.unmount();
      const second = await visit();
      hold("/admin/ideas");
      await approve();
      second.unmount();
      vi.unstubAllGlobals();
      install();
      await visit();
      expect(row(1).getByRole("button", { name: "Approve" })).toBeEnabled();
    });
  });

  /** A bulk park of #1, #2 and #3 (rows 11 to 13); `refusals` answers the undo of a row. */
  async function parkThree(refusals: Record<number, () => Response | undefined>) {
    const base = globalThis.fetch;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/admin/ideas/bulk") {
          const results = [1, 2, 3].map((n) => ({ number: n, ok: true, error: null, result: { audit_id: 10 + n } }));
          return new Response(JSON.stringify({ results, succeeded: 3, failed: 0 }));
        }
        const response = await base(url, init);
        if (url !== "/admin/undo") return response;
        const { audit_id } = JSON.parse(init?.body as string) as { audit_id: number };
        const answer = { number: audit_id - 10, action: "park", labels: [], board_synced: true };
        return refusals[audit_id]?.() ?? new Response(JSON.stringify(answer));
      }),
    );
    await visit();
    for (const n of [1, 2, 3]) await userEvent.click(screen.getByLabelText(`Select #${n}`));
    await userEvent.click(screen.getByRole("button", { name: "Park selected" }));
    await screen.findByText("Last: park on 3 ideas");
    await userEvent.click(screen.getByRole("button", { name: "Undo last" }));
  }

  it("passes over a row the hub refuses for good and says which did not come back", async () => {
    await parkThree({ 12: () => failure("#2 changed since; nothing was undone", 409) });
    expect(await screen.findByText("Undid park on 2 of 3 ideas; not #2")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("#2 changed since");
    expect(undos()).toEqual([{ audit_id: 13 }, { audit_id: 12 }, { audit_id: 11 }]);
    expect(screen.getByRole("button", { name: "Undo last" })).toBeDisabled();
    expect(screen.getByText("nothing to undo")).toBeInTheDocument();
  });

  it("stops at a server error, counts what is left, and clears the error on the next try", async () => {
    let down = true;
    await parkThree({ 12: () => (down ? failure("the hub answered HTTP 502") : undefined) });
    expect(await screen.findByText("Last: park on 2 ideas")).toBeInTheDocument();
    expect(screen.getByText("Undid park on #3")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("502");
    expect(undos()).toEqual([{ audit_id: 13 }, { audit_id: 12 }]);
    down = false;
    await userEvent.click(screen.getByRole("button", { name: "Undo last" }));
    expect(await screen.findByText("Undid park on 2 ideas")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(undos().slice(2)).toEqual([{ audit_id: 12 }, { audit_id: 11 }]);
  });

  describe("Undo last after an edit", () => {
    /** Saves the edit form of #1; `audit_id` is what the hub answers, none for an older hub. */
    async function save(audit_id: number | undefined, change: () => Promise<void>) {
      const base = globalThis.fetch;
      vi.stubGlobal(
        "fetch",
        vi.fn(async (url: string, init?: RequestInit) => {
          const response = await base(url, init);
          if (init?.method === "PATCH") return new Response(JSON.stringify({ number: 1, action: "edit", audit_id }));
          if (url !== "/admin/undo") return response;
          return new Response(JSON.stringify({ number: 1, action: "edit", labels: ["idea", "agent-generated"] }));
        }),
      );
      await visit();
      await userEvent.click(row(1).getByRole("button", { name: "Park" })); // something to name before the edit
      await screen.findByText("Last: park #1");
      await userEvent.click(row(1).getByRole("button", { name: "Edit" }));
      await change();
      await userEvent.click(screen.getByRole("button", { name: "Save edit" }));
      await settle();
    }
    const epic = () => userEvent.click(screen.getByLabelText("Epic", { selector: "input" }));
    const retitle = () => userEvent.type(screen.getByLabelText("Title for #1"), " again");

    it("names the edit's row", async () => {
      await save(55, epic);
      await userEvent.click(screen.getByRole("button", { name: "Undo last" }));
      expect(await screen.findByText("Undid edit on #1")).toBeInTheDocument();
      expect(undos()).toEqual([{ audit_id: 55 }]);
    });

    it("says that a new title stays", async () => {
      await save(55, async () => {
        await epic();
        await retitle();
      });
      await userEvent.click(screen.getByRole("button", { name: "Undo last" }));
      expect(await screen.findByText("Undid edit on #1 (the new title stays)")).toBeInTheDocument();
    });

    it.each([
      ["only the title changed", 55, retitle],
      ["the hub names no row", undefined, epic],
    ])("offers nothing when %s", async (_why, audit_id, change) => {
      await save(audit_id, change);
      expect(screen.getByText("nothing to undo")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Undo last" })).toBeDisabled();
    });
  });

  it("offers nothing after a row action on a hub that names no row", async () => {
    auditSeq = 0;
    const base = globalThis.fetch;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const response = await base(url, init);
        return url === "/admin/ideas/1/park" ? new Response(JSON.stringify({ number: 1, action: "park" })) : response;
      }),
    );
    await visit();
    await userEvent.click(row(1).getByRole("button", { name: "Park" }));
    await settle();
    expect(screen.getByText("nothing to undo")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Undo last" })).toBeDisabled();
    expect(undos()).toEqual([]);
  });
});

describe("a double tap on a form that writes", () => {
  /** Answers every `method` request only when released. */
  function holdWrites(method: string) {
    const base = globalThis.fetch;
    const waiting: ((response: Response) => void)[] = [];
    const sent: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        if (init?.method !== method || !url.startsWith("/admin/ideas")) return base(url, init);
        sent.push(url);
        return new Promise<Response>((resolve) => waiting.push(resolve));
      }),
    );
    const answer = async (status: number) => {
      await act(async () => waiting.shift()?.(new Response(JSON.stringify({ detail: "GitHub request failed", number: 9 }), { status })));
      await settle();
    };
    return { sent, answer };
  }
  const doubleTap = (button: HTMLElement) =>
    act(() => {
      button.click();
      button.click();
    });

  beforeEach(() => {
    setAdminToken("tok");
    install();
  });

  it("adds one idea, keeps the text when that fails, and can then send again", async () => {
    const { sent, answer } = holdWrites("POST");
    await showSections(catalog, ["idea-add"]);
    const title = screen.getByLabelText("New idea title");
    await userEvent.type(title, "Fresh");
    const add = screen.getByRole("button", { name: "Add idea" });
    await doubleTap(add);
    expect(sent).toHaveLength(1);
    expect(add).toBeDisabled();
    await answer(502);
    expect(title).toHaveValue("Fresh");
    expect(add).toBeEnabled();
    await userEvent.click(add);
    await answer(201);
    expect(sent).toHaveLength(2);
    expect(title).toHaveValue("");
    expect(add).toBeEnabled();
  });

  it("saves an edit once, and can send again after a failure", async () => {
    const { sent, answer } = holdWrites("PATCH");
    await showSections(catalog, ["idea-list"]);
    await userEvent.click(within(list().getByText("Idea 1").closest("li") as HTMLElement).getByRole("button", { name: "Edit" }));
    await userEvent.type(screen.getByLabelText("Title for #1"), "!");
    const save = screen.getByRole("button", { name: "Save edit" });
    await doubleTap(save);
    expect(sent).toHaveLength(1);
    expect(save).toBeDisabled();
    await answer(502);
    expect(screen.getByLabelText("Title for #1")).toHaveValue("Idea 1!");
    expect(save).toBeEnabled();
    await userEvent.click(save);
    await answer(200);
    expect(sent).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Save edit" })).toBeNull();
  });
});

describe("the Admin header and guests", () => {
  // A public section put on the page: the header is then drawn also for a guest.
  const shown = [...catalog, fake("pub", { area: "admin" })];

  it.each([
    ["a guest is looking", () => json({ active: true, reason: null, until: null })],
    ["guest mode is not known yet", () => new Promise<Response>(() => {})],
  ])("neither shows nor fetches the inbox count while %s", async (_when, guest) => {
    setAdminToken("tok");
    const hub = fakeHub({ "/guest-mode": guest, "/admin/ideas": () => json({ ideas: [idea(1)] }) });
    render(
      <LayoutProvider catalog={shown}>
        <AdminRoute />
      </LayoutProvider>,
    );
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getByRole("heading", { level: 1, name: "Admin" })).toBeInTheDocument();
    expect(screen.queryByText(/Inbox:/)).toBeNull();
    expect(asked(hub, "/admin/ideas")).toBe(0);
  });
});
