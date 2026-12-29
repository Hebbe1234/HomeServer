import { screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { setAdminToken } from "../../api/admin";
import { resetAdminToken } from "../adminToken";
import { json } from "../testHub";
import { showPanel } from "./panelTestUtil";

const epic = (n: number, title: string, label: string, reason: string) => ({
  epic: n,
  title,
  closed: "2026-11-01",
  label,
  keys: [{ kind: "card", name: "x", label, reason }],
});

const VERDICTS = () =>
  json({ verdicts: [epic(1, "Kept thing", "keep", "41 views"), epic(2, "Dead thing", "unused", "2 views")] });

afterEach(() => {
  resetAdminToken();
  localStorage.clear();
});

describe("idea-autopsy", () => {
  it("full: unused epics first, a one-line reason each, and no action buttons", async () => {
    setAdminToken("t");
    await showPanel("idea-autopsy", "full", { "/autopsy": VERDICTS });
    expect(await screen.findByRole("heading", { name: "Idea autopsy" })).toBeInTheDocument();
    const items = screen.getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Dead thing");
    expect(items[0]).toHaveTextContent("unused: 2 views");
    expect(screen.getByText("1 unused")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /retire/i })).toBeNull();
  });

  it("mini: the status and the epics, unused first", async () => {
    setAdminToken("t");
    await showPanel("idea-autopsy", "mini", { "/autopsy": VERDICTS });
    expect(await screen.findByText("1 unused")).toBeInTheDocument();
    expect(screen.getByText("#2 Dead thing, #1 Kept thing")).toBeInTheDocument();
  });

  it("asks for the token only through the host: without one it says Unlock in Admin", async () => {
    const { fetched } = await showPanel("idea-autopsy", "full", { "/autopsy": VERDICTS });
    expect(await screen.findByText(/Unlock in Admin/)).toBeInTheDocument();
    expect(fetched).not.toHaveBeenCalledWith("/autopsy", expect.anything());
  });

  it("a refused token is dropped, so the other admin sections lock too", async () => {
    setAdminToken("old");
    await showPanel("idea-autopsy", "full", { "/autopsy": () => json({ detail: "no" }, 401) });
    await waitFor(() => expect(localStorage.getItem("homeserver.adminToken")).toBeNull());
  });

  it("draws nothing when the hub answers an error", async () => {
    setAdminToken("t");
    const { fetched } = await showPanel("idea-autopsy", "full", { "/autopsy": () => json({}, 404) });
    await vi.waitFor(() => expect(fetched).toHaveBeenCalled());
    expect(screen.queryByRole("heading", { name: "Idea autopsy" })).toBeNull();
  });
});
