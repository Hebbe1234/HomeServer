import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Note, NoteItem } from "../../api/notes";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { calls, fakeHub, json, renderWith, settle } from "../testHub";
import type { View } from "../types";
import { notesCatalog } from "./catalog";
import { NotesNotice } from "../notices";
import { NoteText } from "./NotesSection";

const LIST: NoteItem[] = [
  { path: "Dagbog/a.md", title: "Tur", tags: ["dagbog"], mtime: "2026-12-28T12:00:00Z" },
  { path: "Projekter/b.md", title: "Server", tags: [], mtime: "2026-12-20T12:00:00Z" },
];

function note(extra: Partial<Note> = {}): Note {
  return {
    ...LIST[0]!,
    text: "Se [[Projekter/b|serveren]] og [[Findes ikke]].",
    links: [
      { target: "Projekter/b", path: "Projekter/b.md" },
      { target: "Findes ikke", path: null },
    ],
    backlinks: [{ path: "Projekter/b.md", title: "Server" }],
    ...extra,
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function show(view: View = "full") {
  const result = await renderWith(
    notesCatalog,
    <PageData needsToday={false}>
      <NotesNotice />
      <SectionHost meta={notesCatalog[0]!} view={view} always={false} />
    </PageData>,
  );
  await settle();
  await settle();
  return result;
}

function serve(list: NoteItem[] | null = LIST) {
  return fakeHub({
    "/notes": (url) => (list === null ? json({}, 500) : json(url.includes("tag=") ? list.filter((n) => n.tags.includes("dagbog")) : list)),
    "/notes/tags": () => json([{ tag: "dagbog", count: 1 }]),
    "/notes/Dagbog/a.md": () => json(note()),
  });
}

describe("the notes section", () => {
  it("lists notes by title", async () => {
    serve();
    await show();
    expect(screen.getByRole("button", { name: "Tur" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Server" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /#dagbog/ })).toHaveAttribute("aria-pressed", "false");
  });

  it("loads the list, filters by tag and opens a note", async () => {
    const hub = serve();
    await show();
    fireEvent.click(await screen.findByRole("button", { name: /#dagbog/ }));
    await waitFor(() => expect(hub).toHaveBeenCalledWith("/notes?tag=dagbog", expect.anything()));
    await settle();
    expect(screen.queryByRole("button", { name: "Server" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Tur" }));
    expect(await screen.findByRole("heading", { name: "Tur" })).toBeInTheDocument();
    expect(hub).toHaveBeenCalledWith("/notes/Dagbog/a.md", expect.anything());
    expect(screen.getByRole("region", { name: "Backlinks" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "← All notes" }));
    expect(screen.getByRole("button", { name: "Tur" })).toBeInTheDocument();
  });

  it("draws the three views", async () => {
    serve();
    await show("mini");
    expect(screen.getByRole("region", { name: "Notes" })).toHaveTextContent("2 notes");
    expect(screen.getByRole("region", { name: "Notes" })).toHaveTextContent("Latest: Tur");
    cleanup();
    await show("medium");
    expect(screen.getByRole("button", { name: "Server" })).toBeInTheDocument();
  });

  it("asks the hub once for the whole list", async () => {
    const hub = serve();
    await show();
    expect(calls(hub, "/notes")).toBe(1);
  });

  it("draws nothing without notes, and the page says so", async () => {
    serve([]);
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(view);
      expect(container.querySelector(".slot")).toBeNull();
      expect(screen.getByText("No notes indexed yet.")).toBeInTheDocument();
      cleanup();
    }
  });

  it("draws nothing and the page says so when the hub fails", async () => {
    serve(null);
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(view);
      expect(container.querySelector(".slot")).toBeNull();
      expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Notes");
      cleanup();
    }
  });

  it("is private, and on the Notes page", () => {
    expect(notesCatalog.every((m) => m.private && m.area === "notes")).toBe(true);
  });

  it("has no fixed element ids", async () => {
    serve();
    const { container } = await show();
    fireEvent.click(await screen.findByRole("button", { name: "Tur" }));
    await screen.findByRole("heading", { name: "Tur" });
    const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(ids.some((id) => id.startsWith("note"))).toBe(false);
  });
});

describe("NoteText", () => {
  const open = vi.fn();

  it("makes wikilinks to indexed notes clickable and leaves unresolved ones as text", () => {
    render(<NoteText note={note()} onOpen={open} />);
    fireEvent.click(screen.getByRole("button", { name: "Projekter/b|serveren" }));
    expect(open).toHaveBeenCalledWith("Projekter/b.md");
    expect(screen.queryByRole("button", { name: "Findes ikke" })).toBeNull();
    expect(screen.getByText(/\[\[Findes ikke\]\]/)).toBeInTheDocument();
  });

  it("renders note text containing markup as text, never as HTML", () => {
    const text = '<script>window.hacked = 1</script><img src=x onerror="window.hacked=2"> <b>fed</b>';
    const { container } = render(<NoteText note={note({ text, links: [], backlinks: [] })} onOpen={open} />);
    const body = container.querySelector(".note-text")!;
    expect(body.textContent).toBe(text);
    expect(body.querySelector("script, img, b")).toBeNull();
    expect((window as unknown as { hacked?: number }).hacked).toBeUndefined();
  });
});

describe("a note title with markup", () => {
  it("is escaped", async () => {
    serve([{ ...LIST[0]!, title: "<i>x</i>" }]);
    const { container } = await show();
    expect(container.querySelector("i")).toBeNull();
    expect(screen.getByText("<i>x</i>")).toBeInTheDocument();
  });
});

describe("more notes than the hub sends", () => {
  it("says 50 or more in the mini view", async () => {
    serve(Array.from({ length: 50 }, (_, i) => ({ ...LIST[0]!, path: `n${i}.md` })));
    await show("mini");
    expect(screen.getByText("50 or more notes")).toBeInTheDocument();
  });
});

describe("a tag the hub cannot list", () => {
  it("says so instead of keeping the old notes under it, and can be left again", async () => {
    fakeHub({
      "/notes": (url) => (url.includes("tag=") ? json({}, 500) : json(LIST)),
      "/notes/tags": () => json([{ tag: "dagbog", count: 1 }]),
    });
    await show();
    fireEvent.click(screen.getByRole("button", { name: /#dagbog/ }));
    await settle();
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Notes");
    expect(screen.queryByRole("button", { name: "Server" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /#dagbog/ }));
    await settle();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: "Server" })).toBeInTheDocument();
  });
});

describe("an open note", () => {
  it("is read again when the screen is looked at", async () => {
    let text = "old words";
    fakeHub({
      "/notes": () => json(LIST),
      "/notes/tags": () => json([]),
      "/notes/Dagbog/a.md": () => json(note({ text, links: [], backlinks: [] })),
    });
    await show();
    fireEvent.click(screen.getByRole("button", { name: "Tur" }));
    await screen.findByText("old words");
    text = "new words";
    fireEvent(document, new Event("visibilitychange"));
    expect(await screen.findByText("new words")).toBeInTheDocument();
  });
});

describe("a tag that keeps failing", () => {
  it("keeps its message while the retry is out, and drops it on success", async () => {
    let answer: (() => Promise<Response>) | null = () => Promise.resolve(json({}, 500));
    fakeHub({
      "/notes": (url) => (url.includes("tag=") ? answer!() : json(LIST)),
      "/notes/tags": () => json([{ tag: "dagbog", count: 1 }]),
    });
    await show();
    fireEvent.click(screen.getByRole("button", { name: /#dagbog/ }));
    await settle();
    let release!: (r: Response) => void;
    answer = () => new Promise<Response>((resolve) => (release = resolve));
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await settle();
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Notes");
    release(json(LIST));
    await settle();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
