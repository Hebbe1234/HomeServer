import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Note, NoteItem } from "../api/notes";
import NotesPage, { NotesView } from "./NotesPage";

const NOW = new Date("2026-12-29T12:00:00Z");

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

function view(open: Note | null, onOpen = vi.fn()) {
  render(
    <NotesView
      notes={LIST}
      tags={[{ tag: "dagbog", count: 1 }]}
      tag={null}
      onTag={vi.fn()}
      open={open}
      openError={false}
      onOpen={onOpen}
      onClose={vi.fn()}
      now={NOW}
    />,
  );
  return onOpen;
}

describe("NotesView", () => {
  it("lists notes by title", () => {
    view(null);
    expect(screen.getByRole("button", { name: "Tur" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Server" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /#dagbog/ })).toHaveAttribute("aria-pressed", "false");
  });

  it("opens a note from the list", () => {
    const onOpen = view(null);
    fireEvent.click(screen.getByRole("button", { name: "Server" }));
    expect(onOpen).toHaveBeenCalledWith("Projekter/b.md");
  });

  it("makes wikilinks to indexed notes clickable and leaves unresolved ones as text", () => {
    const onOpen = view(note());
    fireEvent.click(screen.getByRole("button", { name: "Projekter/b|serveren" }));
    expect(onOpen).toHaveBeenCalledWith("Projekter/b.md");
    expect(screen.queryByRole("button", { name: "Findes ikke" })).toBeNull();
    expect(screen.getByText(/\[\[Findes ikke\]\]/)).toBeInTheDocument();
  });

  it("shows backlinks", () => {
    const onOpen = view(note());
    const section = screen.getByRole("region", { name: "Backlinks" });
    fireEvent.click(section.querySelector("button")!);
    expect(onOpen).toHaveBeenCalledWith("Projekter/b.md");
  });

  it("renders note text containing markup as text, never as HTML", () => {
    const text = '<script>window.hacked = 1</script><img src=x onerror="window.hacked=2"> <b>fed</b>';
    const { container } = render(
      <NotesView
        notes={LIST}
        tags={[]}
        tag={null}
        onTag={vi.fn()}
        open={note({ text, links: [], backlinks: [] })}
        openError={false}
        onOpen={vi.fn()}
        onClose={vi.fn()}
        now={NOW}
      />,
    );
    const body = container.querySelector(".note-text")!;
    expect(body.textContent).toBe(text);
    expect(body.querySelector("script, img, b")).toBeNull();
    expect((window as unknown as { hacked?: number }).hacked).toBeUndefined();
  });

  it("escapes a title with markup too", () => {
    const { container } = render(
      <NotesView
        notes={[{ ...LIST[0]!, title: "<i>x</i>" }]}
        tags={[]}
        tag={null}
        onTag={vi.fn()}
        open={null}
        openError={false}
        onOpen={vi.fn()}
        onClose={vi.fn()}
        now={NOW}
      />,
    );
    expect(container.querySelector("i")).toBeNull();
    expect(screen.getByText("<i>x</i>")).toBeInTheDocument();
  });
});

describe("NotesPage", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        const body = url === "/notes/tags" ? [{ tag: "dagbog", count: 1 }] : url.startsWith("/notes/Dagbog") ? note() : LIST;
        return { ok: true, status: 200, json: async () => body };
      }),
    );
  });
  afterEach(() => vi.unstubAllGlobals());

  it("loads the list, filters by tag and opens a note", async () => {
    render(<NotesPage />);
    expect(await screen.findByRole("button", { name: "Tur" })).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /#dagbog/ }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith("/notes?tag=dagbog", expect.anything()));
    fireEvent.click(screen.getByRole("button", { name: "Tur" }));
    expect(await screen.findByRole("heading", { name: "Tur" })).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith("/notes/Dagbog/a.md", expect.anything());
  });
});
