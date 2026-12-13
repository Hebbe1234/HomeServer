import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getAdminToken, setAdminToken, type Task } from "../api/admin";
import BacklogPage from "./BacklogPage";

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

function install(failWith?: { status: number; detail: string }) {
  posts = [];
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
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
        return new Response(JSON.stringify({ number: 1, action: "cancel", labels: [], state: "closed", board_synced: true }));
      }
      if (url === "/admin/undo" && init?.method === "POST") {
        calls.push(url);
        tasks = [task(1), ...tasks];
        return new Response(JSON.stringify({ undone_audit_id: 1, action: "cancel", number: 1, labels: [], board_synced: true }));
      }
      if (url === "/admin/tasks") return new Response(JSON.stringify({ tasks }));
      return new Response("{}", { status: 404 });
    }),
  );
}

beforeEach(() => {
  cancelFails = false;
  localStorage.clear();
  tasks = [
    task(1),
    task(2, { status: "working", needs_human: true }),
    task(3, { status: "in_review", pr_url: "https://example.test/pr/9" }),
  ];
});
afterEach(() => vi.unstubAllGlobals());

describe("BacklogPage", () => {
  it("asks for the token first and saves it", async () => {
    install();
    render(<BacklogPage />);
    await userEvent.type(screen.getByLabelText("Admin token"), "tok");
    await userEvent.click(screen.getByRole("button", { name: "Save token" }));
    expect(getAdminToken()).toBe("tok");
    expect(await screen.findByText("Task 1")).toBeInTheDocument();
  });

  it("lists tasks with status chips and links", async () => {
    setAdminToken("tok");
    install();
    render(<BacklogPage />);
    expect(screen.getByText("Loading…")).toBeInTheDocument();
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
    render(<BacklogPage />);
    expect(await screen.findByText("The queue is empty")).toBeInTheDocument();
  });

  it("shows an error", async () => {
    setAdminToken("tok");
    install({ status: 502, detail: "GitHub is down" });
    render(<BacklogPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("GitHub is down");
  });

  it("returns to the token form when the token is rejected", async () => {
    setAdminToken("bad");
    install({ status: 401, detail: "no" });
    render(<BacklogPage />);
    expect(await screen.findByText(/rejected that token/)).toBeInTheDocument();
    expect(getAdminToken()).toBeNull();
  });

  it("does not submit without a title", async () => {
    setAdminToken("tok");
    install();
    render(<BacklogPage />);
    await screen.findByText("Task 1");
    await userEvent.click(screen.getByRole("button", { name: "Add task" }));
    expect(posts).toEqual([]);
    expect(screen.getByRole("alert")).toHaveTextContent("Give the task a title");
  });

  it("adds a task, links the issue, and refreshes the list", async () => {
    setAdminToken("tok");
    install();
    render(<BacklogPage />);
    await screen.findByText("Task 1");
    await userEvent.type(screen.getByLabelText("Task title"), "  Fresh  ");
    await userEvent.type(screen.getByLabelText("Task details"), "do it");
    await userEvent.click(screen.getByLabelText("Needs me"));
    await userEvent.click(screen.getByRole("button", { name: "Add task" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Added #80");
    expect(screen.getByRole("link", { name: "View issue #80" })).toHaveAttribute("href", "https://example.test/80");
    expect(posts).toEqual([{ title: "Fresh", body: "do it", needs_human: true }]);
    await waitFor(() => expect(screen.getByText("Fresh")).toBeInTheDocument());
    expect(screen.getByLabelText("Task title")).toHaveValue("");
  });

  it("offers Cancel only on queued rows", async () => {
    setAdminToken("tok");
    install();
    render(<BacklogPage />);
    await screen.findByText("Task 1");
    expect(screen.getAllByRole("button", { name: /^Cancel #/ })).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Cancel #1" })).toBeInTheDocument();
  });

  it("folds the add form under a closed heading", async () => {
    setAdminToken("tok");
    install();
    render(<BacklogPage />);
    await screen.findByText("Task 1");
    expect(screen.getByRole("heading", { name: "Add task" }).closest("details")).not.toHaveAttribute("open");
  });

  it("keeps Cancel behind a closed More control, only on queued rows", async () => {
    setAdminToken("tok");
    install();
    render(<BacklogPage />);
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
    render(<BacklogPage />);
    await screen.findByText("Task 1");
    await userEvent.click(screen.getByRole("button", { name: "Cancel #1" }));
    expect(calls).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Confirm cancel #1" }));
    await waitFor(() => expect(screen.queryByText("Task 1")).not.toBeInTheDocument());
    expect(calls).toEqual(["/admin/tasks/1/cancel"]);
    expect(screen.getByRole("status")).toHaveTextContent("Cancelled #1");
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByText("Task 1")).toBeInTheDocument();
    expect(calls).toEqual(["/admin/tasks/1/cancel", "/admin/undo"]);
    expect(screen.queryByRole("button", { name: "Undo" })).not.toBeInTheDocument();
  });

  it("keeps the task when the confirmation is dismissed", async () => {
    setAdminToken("tok");
    install();
    render(<BacklogPage />);
    await screen.findByText("Task 1");
    await userEvent.click(screen.getByRole("button", { name: "Cancel #1" }));
    await userEvent.click(screen.getByRole("button", { name: "Keep #1" }));
    expect(screen.getByRole("button", { name: "Cancel #1" })).toBeInTheDocument();
    expect(calls).toEqual([]);
  });

  it("shows the refusal when the task is already being worked on", async () => {
    setAdminToken("tok");
    cancelFails = true;
    install();
    render(<BacklogPage />);
    await screen.findByText("Task 1");
    await userEvent.click(screen.getByRole("button", { name: "Cancel #1" }));
    await userEvent.click(screen.getByRole("button", { name: "Confirm cancel #1" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already being worked on");
    expect(screen.getByText("Task 1")).toBeInTheDocument();
  });
});
