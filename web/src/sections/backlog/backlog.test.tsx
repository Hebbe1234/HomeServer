import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getAdminToken, setAdminToken, type Task } from "../../api/admin";
import { resetAdminToken } from "../adminToken";
import { resetAnswered } from "../answered";
import { LayoutPage } from "../LayoutPage";
import { showSections } from "../showSections";
import { calls as asked, docOf, fake, fakeHub, json, renderWith, settle, type Handler } from "../testHub";
import { backlogCatalog } from "./catalog";
import { BacklogLocked, BacklogMessages, QueueCount } from "./page";
import { resetBacklog } from "./store";

const task = (number: number, over: Partial<Task> = {}): Task => ({
  number,
  title: `Task ${number}`,
  url: `https://example.test/${number}`,
  labels: ["feature"],
  needs_human: false,
  status: "queued",
  pr_url: null,
  ...over,
});

let tasks: Task[];
let posts: unknown[];
let calls: string[];
let cancelFails = false;
let undoRefused = false;
let undos: unknown[] = [];
let layout: Handler | null = null;

async function page() {
  await renderWith(
    backlogCatalog,
    <LayoutPage id="backlog" notice={<BacklogMessages />} extra={<QueueCount />} locked={<BacklogLocked />} />,
  );
  for (let i = 0; i < 4; i++) await settle();
}

function install(failWith?: { status: number; detail: string }) {
  posts = [];
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/guest-mode") return new Response(JSON.stringify({ active: false, reason: null, until: null }));
      if (url === "/ui/layout") return layout ? layout("") : new Response(JSON.stringify({ version: null, doc: null, can_undo: false }));
      if (failWith) return new Response(JSON.stringify({ detail: failWith.detail }), { status: failWith.status });
      if (url === "/admin/tasks" && init?.method === "POST") {
        posts.push(JSON.parse(init.body as string));
        tasks = [task(80, { title: "Fresh" }), ...tasks];
        return new Response(JSON.stringify({ number: 80, url: "https://example.test/80", labels: [], board_synced: true }), { status: 201 });
      }
      if (url === "/admin/tasks/1/cancel" && init?.method === "POST") {
        calls.push(url);
        if (cancelFails) return new Response(JSON.stringify({ detail: "Task is already being worked on" }), { status: 409 });
        tasks = tasks.filter((t) => t.number !== 1);
        return new Response(JSON.stringify({ number: 1, action: "cancel", labels: [], state: "closed", board_synced: true, audit_id: 41 }));
      }
      if (url === "/admin/undo" && init?.method === "POST") {
        calls.push(url);
        undos.push(init.body ? JSON.parse(init.body as string) : null);
        if (undoRefused) return new Response(JSON.stringify({ detail: "A newer action on #1 must be undone first" }), { status: 409 });
        tasks = [task(1), ...tasks];
        return new Response(JSON.stringify({ undone_audit_id: 1, action: "cancel", number: 1, labels: [], board_synced: true }));
      }
      if (url === "/admin/tasks") return new Response(JSON.stringify({ tasks }));
      return new Response("{}", { status: 404 });
    }),
  );
}

/** Lets a change reach the hub and the list be read again. */
async function answered() {
  for (let i = 0; i < 4; i++) await settle();
}

beforeEach(() => {
  cancelFails = false;
  undoRefused = false;
  undos = [];
  layout = null;
  localStorage.clear();
  tasks = [
    task(1),
    task(2, { status: "working", needs_human: true }),
    task(3, { status: "in_review", pr_url: "https://example.test/pr/9" }),
  ];
});
afterEach(() => {
  cleanup(); // before the stores are emptied
  vi.useRealTimers();
  vi.unstubAllGlobals();
  resetBacklog();
  resetAdminToken();
  resetAnswered();
});

describe("the Backlog page", () => {
  it("asks for the token first and saves it", async () => {
    install();
    await page();
    await userEvent.type(screen.getByLabelText("Admin token"), "tok");
    await answered();
    await userEvent.click(screen.getByRole("button", { name: "Save token" }));
    await answered();
    expect(getAdminToken()).toBe("tok");
    expect(await screen.findByText("Task 1")).toBeInTheDocument();
  });

  it("lists tasks with status chips and links", async () => {
    setAdminToken("tok");
    install();
    await page();
    expect(await screen.findByText("Task 1")).toBeInTheDocument();
    expect(screen.getByText("queued")).toBeInTheDocument();
    expect(screen.getByText("working")).toBeInTheDocument();
    expect(screen.getByText("in review")).toBeInTheDocument();
    expect(screen.getByText("needs me")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "PR" })).toHaveAttribute("href", "https://example.test/pr/9");
    expect(screen.getByRole("link", { name: "#1" })).toHaveAttribute("href", "https://example.test/1");
  });

  it("shows an empty state", async () => {
    setAdminToken("tok");
    tasks = [];
    install();
    await page();
    expect(await screen.findByText("The queue is empty")).toBeInTheDocument();
  });

  it("shows an error", async () => {
    setAdminToken("tok");
    install({ status: 502, detail: "GitHub is down" });
    await page();
    expect(await screen.findByRole("alert")).toHaveTextContent("GitHub is down");
  });

  it("returns to the token form when the token is rejected", async () => {
    setAdminToken("bad");
    install({ status: 401, detail: "no" });
    await page();
    expect(await screen.findByText(/rejected that token/)).toBeInTheDocument();
    expect(getAdminToken()).toBeNull();
  });

  it("does not submit without a title", async () => {
    setAdminToken("tok");
    install();
    await page();
    await screen.findByText("Task 1");
    await userEvent.click(screen.getByRole("button", { name: "Add task" }));
    await answered();
    expect(posts).toEqual([]);
    expect(screen.getByRole("alert")).toHaveTextContent("Give the task a title");
  });

  it("adds a task, links the issue, and refreshes the list", async () => {
    setAdminToken("tok");
    install();
    await page();
    await screen.findByText("Task 1");
    await userEvent.type(screen.getByLabelText("Task title"), "  Fresh  ");
    await answered();
    await userEvent.type(screen.getByLabelText("Task details"), "do it");
    await answered();
    await userEvent.click(screen.getByLabelText("Needs me"));
    await answered();
    await userEvent.click(screen.getByRole("button", { name: "Add task" }));
    await answered();
    expect(await screen.findByRole("status")).toHaveTextContent("Added #80");
    expect(screen.getByRole("link", { name: "View issue #80" })).toHaveAttribute("href", "https://example.test/80");
    expect(posts).toEqual([{ title: "Fresh", body: "do it", needs_human: true }]);
    await waitFor(() => expect(screen.getByText("Fresh")).toBeInTheDocument());
    expect(screen.getByLabelText("Task title")).toHaveValue("");
  });

  it("offers Cancel only on queued rows", async () => {
    setAdminToken("tok");
    install();
    await page();
    await screen.findByText("Task 1");
    expect(screen.getAllByRole("button", { name: /^Cancel #/ })).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Cancel #1" })).toBeInTheDocument();
  });

  it("folds the add form under a closed heading", async () => {
    setAdminToken("tok");
    install();
    await page();
    await screen.findByText("Task 1");
    expect(screen.getByRole("heading", { name: "Add task" }).closest("details")).not.toHaveAttribute("open");
  });

  it("keeps Cancel behind a closed More control, only on queued rows", async () => {
    setAdminToken("tok");
    install();
    await page();
    await screen.findByText("Task 1");
    const more = screen.getAllByText("More");
    expect(more).toHaveLength(1);
    const details = more[0]?.closest("details") as HTMLElement;
    expect(details).not.toHaveAttribute("open");
    expect(within(details).getByRole("button", { name: "Cancel #1" })).toBeInTheDocument();
  });

  it("asks to confirm, cancels, removes the row, and undoes from the toast", async () => {
    setAdminToken("tok");
    install();
    await page();
    await screen.findByText("Task 1");
    await userEvent.click(screen.getByRole("button", { name: "Cancel #1" }));
    await answered();
    expect(calls).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Confirm cancel #1" }));
    await answered();
    await waitFor(() => expect(screen.queryByText("Task 1")).not.toBeInTheDocument());
    expect(calls).toEqual(["/admin/tasks/1/cancel"]);
    expect(screen.getByRole("status")).toHaveTextContent("Cancelled #1");
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    await answered();
    expect(await screen.findByText("Task 1")).toBeInTheDocument();
    expect(calls).toEqual(["/admin/tasks/1/cancel", "/admin/undo"]);
    expect(screen.queryByRole("button", { name: "Undo" })).not.toBeInTheDocument();
  });

  it("keeps the task when the confirmation is dismissed", async () => {
    setAdminToken("tok");
    install();
    await page();
    await screen.findByText("Task 1");
    await userEvent.click(screen.getByRole("button", { name: "Cancel #1" }));
    await answered();
    await userEvent.click(screen.getByRole("button", { name: "Keep #1" }));
    await answered();
    expect(screen.getByRole("button", { name: "Cancel #1" })).toBeInTheDocument();
    expect(calls).toEqual([]);
  });

  it("shows the refusal when the task is already being worked on", async () => {
    setAdminToken("tok");
    cancelFails = true;
    install();
    await page();
    await screen.findByText("Task 1");
    await userEvent.click(screen.getByRole("button", { name: "Cancel #1" }));
    await answered();
    await userEvent.click(screen.getByRole("button", { name: "Confirm cancel #1" }));
    await answered();
    expect(await screen.findByRole("alert")).toHaveTextContent("already being worked on");
    expect(screen.getByText("Task 1")).toBeInTheDocument();
  });
});

describe("the backlog sections", () => {
  const show = async (ids: string[], view: "mini" | "medium" | "full" = "full") => {
    await showSections(backlogCatalog, ids, { view });
  };

  it("says Loading before the first answer", async () => {
    setAdminToken("tok");
    install();
    const real = fetch;
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) =>
      url === "/admin/tasks" ? new Promise<Response>(() => {}) : real(url, init),
    );
    await page();
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    expect(screen.getByText("Queue: 0")).toBeInTheDocument();
  });

  it("shows the queue count", async () => {
    setAdminToken("tok");
    install();
    await page();
    expect(screen.getByText("Queue: 3")).toBeInTheDocument();
  });

  it("only offers the way to Admin without a token away from its page", async () => {
    install();
    await show(["backlog-add", "backlog-queue"]);
    expect(screen.getAllByRole("link", { name: "Unlock in Admin" })).toHaveLength(2);
    expect(screen.queryByLabelText("Admin token")).toBeNull();
  });

  it("has a short mini for each", async () => {
    setAdminToken("tok");
    install();
    await show(["backlog-queue", "backlog-add"], "mini");
    expect(screen.getByText("3 tasks in the queue")).toBeInTheDocument();
    expect(screen.getByText("1 working, 1 in review")).toBeInTheDocument();
    expect(screen.getByText("1 needs me")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add a task" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("says one and none in the mini", async () => {
    setAdminToken("tok");
    tasks = [task(1)];
    install();
    await show(["backlog-queue"], "mini");
    expect(screen.getByText("1 task in the queue")).toBeInTheDocument();
  });

  it("shows five and a link to the rest in the medium view", async () => {
    setAdminToken("tok");
    tasks = [1, 2, 3, 4, 5, 6, 7].map((n) => task(n));
    install();
    await show(["backlog-queue"], "medium");
    expect(screen.getByRole("heading", { name: "Backlog queue" })).toBeInTheDocument();
    expect(screen.queryByText("Task 6")).toBeNull();
    expect(screen.getByRole("link", { name: "2 more" })).toHaveAttribute("href", "#/x/backlog-queue");
  });

  it("shows an added task and a cancel in every copy", async () => {
    setAdminToken("tok");
    install();
    await show(["backlog-add", "backlog-queue", "backlog-queue"]);
    await userEvent.type(screen.getByLabelText("Task title"), "Fresh");
    await answered();
    await userEvent.click(screen.getByRole("button", { name: "Add task" }));
    await answered();
    expect(screen.getAllByText("Fresh")).toHaveLength(2);
    expect(screen.getAllByRole("link", { name: "View issue #80" }).length).toBeGreaterThan(0);
    await userEvent.click(screen.getAllByRole("button", { name: "Cancel #1" })[0]!);
    await answered();
    await userEvent.click(screen.getByRole("button", { name: "Confirm cancel #1" }));
    await answered();
    expect(screen.queryByText("Task 1")).toBeNull();
    expect(screen.getAllByRole("button", { name: "Undo" })).toHaveLength(2);
  });

  it("keeps the messages in the sections when they are on another page", async () => {
    setAdminToken("tok");
    layout = () => new Response(JSON.stringify({ version: 1, can_undo: false, doc: docOf({ home: [{ section: "backlog-queue", always: false, placed: false }] }, ["backlog-add", "backlog-queue"]) }));
    install();
    await renderWith(backlogCatalog, <LayoutPage id="home" />);
    for (let i = 0; i < 4; i++) await settle();
    await userEvent.click(screen.getByRole("button", { name: "Cancel #1" }));
    await answered();
    await userEvent.click(screen.getByRole("button", { name: "Confirm cancel #1" }));
    await answered();
    expect(screen.getByRole("status")).toHaveTextContent("Cancelled #1");
  });

  it("forgets the messages when the page is left", async () => {
    setAdminToken("tok");
    install();
    const first = await renderWith(backlogCatalog, <LayoutPage id="backlog" notice={<BacklogMessages />} />);
    for (let i = 0; i < 4; i++) await settle();
    await userEvent.click(screen.getByRole("button", { name: "Cancel #1" }));
    await answered();
    await userEvent.click(screen.getByRole("button", { name: "Confirm cancel #1" }));
    await answered();
    first.unmount();
    await answered();
    await page();
    expect(screen.queryByText(/Cancelled #1/)).toBeNull();
  });
});

describe("late and old answers", () => {
  const cancelFirst = async () => {
    await userEvent.click(screen.getByRole("button", { name: "Cancel #1" }));
    await answered();
    await userEvent.click(screen.getByRole("button", { name: "Confirm cancel #1" }));
    await answered();
  };
  /** Holds back the answer to one request until called. */
  const hold = (path: string, answer: () => Response) => {
    const real = fetch;
    let release = () => {};
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) =>
      url === path && init?.method === "POST"
        ? new Promise<Response>((resolve) => {
            release = () => resolve(answer());
          })
        : real(url, init),
    );
    return () => release();
  };

  it("undoes exactly its own cancel", async () => {
    setAdminToken("tok");
    install();
    await page();
    await cancelFirst();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    await answered();
    expect(undos).toEqual([{ audit_id: 41 }]);
  });

  it("says why the hub would not undo", async () => {
    setAdminToken("tok");
    undoRefused = true;
    install();
    await page();
    await cancelFirst();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    await answered();
    expect(screen.getByRole("alert")).toHaveTextContent("A newer action on #1 must be undone first");
  });

  it("forgets an answer that comes after the page was left", async () => {
    setAdminToken("tok");
    install();
    const release = hold("/admin/tasks/1/cancel", () => new Response(JSON.stringify({ number: 1, audit_id: 41 })));
    const first = await renderWith(backlogCatalog, <LayoutPage id="backlog" notice={<BacklogMessages />} />);
    for (let i = 0; i < 4; i++) await settle();
    await cancelFirst();
    first.unmount();
    await answered();
    await act(async () => release());
    await answered();
    await page();
    expect(screen.queryByText(/Cancelled #1/)).toBeNull();
  });

  it("does not drop a newer token for a late refusal of the old one", async () => {
    setAdminToken("tok");
    install();
    const release = hold("/admin/tasks/1/cancel", () => new Response("{}", { status: 401 }));
    await page();
    await cancelFirst();
    act(() => setAdminToken("newer"));
    await act(async () => release());
    await answered();
    expect(getAdminToken()).toBe("newer");
  });

  it.each([
    ["added and cancelled", false],
    ["error", true],
  ])("drops the %s messages after ten minutes", async (_name, fails) => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    setAdminToken("tok");
    cancelFails = fails;
    install();
    await page();
    await userEvent.type(screen.getByLabelText("Task title"), "Fresh");
    await userEvent.click(screen.getByRole("button", { name: "Add task" }));
    await answered();
    await cancelFirst();
    expect(screen.queryAllByText(/Added #80|Cancelled #1|already being worked on/).length).toBeGreaterThan(0);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10 * 60_000 + 1);
    });
    expect(screen.queryByText(/Added #80/)).toBeNull();
    expect(screen.queryByText(/Cancelled #1/)).toBeNull();
    expect(screen.queryByText(/already being worked on/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("shows an added task's message in a queue placed elsewhere", async () => {
    setAdminToken("tok");
    install();
    await showSections(backlogCatalog, ["backlog-add", "backlog-queue"]);
    await userEvent.type(screen.getByLabelText("Task title"), "Fresh");
    await userEvent.click(screen.getByRole("button", { name: "Add task" }));
    await answered();
    const queue = document.querySelector<HTMLElement>('[data-slot="backlog-queue"]')!;
    expect(within(queue).getByRole("link", { name: "View issue #80" })).toBeInTheDocument();
  });
});

describe("the Backlog header and guests", () => {
  // A public section put on the page: the header is then drawn also for a guest.
  const shown = [...backlogCatalog, fake("pub", { area: "backlog" })];

  it.each([
    ["a guest is looking", () => json({ active: true, reason: null, until: null })],
    ["guest mode is not known yet", () => new Promise<Response>(() => {})],
  ])("neither shows nor fetches the queue count while %s", async (_when, guest) => {
    setAdminToken("tok");
    const hub = fakeHub({ "/guest-mode": guest, "/admin/tasks": () => json({ tasks: [task(1)] }) });
    await renderWith(shown, <LayoutPage id="backlog" extra={<QueueCount />} />);
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getByRole("heading", { level: 1, name: "Backlog" })).toBeInTheDocument();
    expect(screen.queryByText(/Queue:/)).toBeNull();
    expect(asked(hub, "/admin/tasks")).toBe(0);
  });
});
