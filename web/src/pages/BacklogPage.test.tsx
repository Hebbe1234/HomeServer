import { render, screen, waitFor } from "@testing-library/react";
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

function install(failWith?: { status: number; detail: string }) {
  posts = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (failWith) return new Response(JSON.stringify({ detail: failWith.detail }), { status: failWith.status });
      if (url === "/admin/tasks" && init?.method === "POST") {
        posts.push(JSON.parse(init.body as string));
        tasks = [task(80, { title: "Fresh" }), ...tasks];
        return new Response(JSON.stringify({ number: 80, url: "https://example.test/80", labels: [], board_synced: true }), { status: 201 });
      }
      if (url === "/admin/tasks") return new Response(JSON.stringify({ tasks }));
      return new Response("{}", { status: 404 });
    }),
  );
}

beforeEach(() => {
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
});
