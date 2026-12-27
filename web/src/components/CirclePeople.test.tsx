import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import CirclePeople from "./CirclePeople";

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
const PIA = { ...METTE, name: "Pia", person_id: 2, birthday_id: null, target_gap_days: 30 };
const PIA_ROW = { id: 2, name: "Pia", aliases: ["Pi"], muted: false, target_gap_days: 30, birthday_id: null };
const LARS_ROW = { id: 3, name: "Lars", aliases: [], muted: true, target_gap_days: null, birthday_id: 8 };

let calls: { url: string; method: string; body: unknown }[];

function install(opts: { entries?: unknown[]; people?: unknown[]; failWrites?: boolean; failLoad?: boolean } = {}) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ url, method, body: init?.body ? JSON.parse(init.body as string) : undefined });
      if (opts.failLoad && method === "GET") return new Response(null, { status: 500 });
      if (method !== "GET") return opts.failWrites ? new Response(null, { status: 422 }) : new Response(null, { status: 204 });
      if (url === "/circle?all=true") return new Response(JSON.stringify({ people: opts.entries ?? [METTE, PIA] }));
      return new Response(JSON.stringify(opts.people ?? [PIA_ROW, LARS_ROW]));
    }),
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("CirclePeople", () => {
  it("links each name to the person page", async () => {
    install();
    render(<CirclePeople />);
    expect(await screen.findByRole("link", { name: "Mette" })).toHaveAttribute("href", "#/p/Mette");
    expect(screen.getByRole("link", { name: "Pia" })).toHaveAttribute("href", "#/p/Pia");
  });

  it("lists tracked, muted and settings-only people", async () => {
    install({ people: [PIA_ROW, LARS_ROW, { ...PIA_ROW, id: 4, name: "Dorthe", aliases: ["Do"], target_gap_days: null }] });
    render(<CirclePeople />);
    expect(await screen.findByText("Mette")).toBeInTheDocument();
    expect(screen.getByText(/last seen 2026-10-01, usually every 35 days, 5 meetings/)).toBeInTheDocument();
    expect(screen.getByText(/target 30 days/)).toBeInTheDocument();
    expect(screen.getByText("muted")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Unmute Lars" })).toBeInTheDocument();
    expect(screen.getByText(/needs at least 3 meetings/)).toBeInTheDocument();
    expect(screen.getByLabelText("Aliases for Pia")).toHaveValue("Pi");
    expect(screen.getByText("3 people")).toBeInTheDocument();
  });

  it("mutes a birthday person by creating settings, and a person with settings by patching", async () => {
    install();
    render(<CirclePeople />);
    await userEvent.click(await screen.findByRole("button", { name: "Mute Mette" }));
    expect(calls.find((c) => c.method === "POST")).toMatchObject({
      url: "/circle/people",
      body: { name: "Mette", birthday_id: 7, muted: true },
    });
    await userEvent.click(screen.getByRole("button", { name: "Mute Pia" }));
    expect(calls.find((c) => c.method === "PATCH")).toMatchObject({ url: "/circle/people/2", body: { muted: true } });
  });

  it("unmutes, saves aliases and a target gap, and removes", async () => {
    install();
    render(<CirclePeople />);
    await userEvent.click(await screen.findByRole("button", { name: "Unmute Lars" }));
    expect(calls.find((c) => c.url === "/circle/people/3")).toMatchObject({ method: "PATCH", body: { muted: false } });

    fireEvent.change(screen.getByLabelText("Aliases for Pia"), { target: { value: "Pi, Pia K, " } });
    await userEvent.click(screen.getAllByRole("button", { name: "Save aliases" })[1]!);
    expect(calls.filter((c) => c.method === "PATCH").at(-1)?.body).toEqual({ aliases: ["Pi", "Pia K"] });

    fireEvent.change(screen.getByLabelText("Target gap in days for Pia"), { target: { value: "" } });
    await userEvent.click(screen.getAllByRole("button", { name: "Save gap" })[1]!);
    expect(calls.filter((c) => c.method === "PATCH").at(-1)?.body).toEqual({ target_gap_days: null });

    await userEvent.click(screen.getByRole("button", { name: "Remove Pia" }));
    expect(calls.at(-3)).toMatchObject({ method: "DELETE", url: "/circle/people/2" });
  });

  it("adds a person with aliases and reloads", async () => {
    install();
    render(<CirclePeople />);
    fireEvent.change(await screen.findByLabelText("New person"), { target: { value: " Dorthe " } });
    fireEvent.change(screen.getByLabelText("New person aliases"), { target: { value: "Do, Dodo" } });
    await userEvent.click(screen.getByRole("button", { name: "Add person" }));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ name: "Dorthe", aliases: ["Do", "Dodo"] });
    expect(screen.getByLabelText("New person")).toHaveValue("");
    expect(calls.filter((c) => c.url === "/circle?all=true")).toHaveLength(2);
  });

  it("shows the error and keeps the form when saving fails", async () => {
    install({ failWrites: true });
    render(<CirclePeople />);
    await userEvent.click(await screen.findByRole("button", { name: "Mute Mette" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("HTTP 422");
    fireEvent.change(screen.getByLabelText("Target gap in days for Mette"), { target: { value: "x" } });
    await userEvent.click(screen.getAllByRole("button", { name: "Save gap" })[0]!);
    expect(await screen.findByRole("alert")).toHaveTextContent("whole number");
  });

  it("says nobody is tracked yet, and hides when the hub does not answer", async () => {
    install({ entries: [], people: [] });
    const { unmount } = render(<CirclePeople />);
    expect(await screen.findByText("Nobody has three meetings yet.")).toBeInTheDocument();
    unmount();
    install({ failLoad: true });
    const { container } = render(<CirclePeople />);
    await vi.waitFor(() => expect(calls.length).toBeGreaterThan(0));
    expect(container).toBeEmptyDOMElement();
  });
});
