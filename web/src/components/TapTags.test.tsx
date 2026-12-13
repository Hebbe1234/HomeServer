import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAdminToken } from "../api/admin";
import TapTags from "./TapTags";

const tag = (id: number, label: string, enabled = true) => ({
  id,
  label,
  action: "log" as const,
  ack_key: null,
  timer_minutes: null,
  enabled,
});

beforeEach(() => {
  localStorage.clear();
  setAdminToken("tok");
});
afterEach(() => vi.unstubAllGlobals());

describe("TapTags", () => {
  it("lists tags, disables one and shows a rotated token once", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/admin/tap/tags/1/enabled")
        return new Response(JSON.stringify(tag(1, "Door", false)), {
          status: 200,
        });
      if (url === "/admin/tap/tags/1/rotate") {
        return new Response(
          JSON.stringify({ id: 1, token: "NEW", path: "/tap/1?t=NEW" }),
          { status: 200 },
        );
      }
      void init;
      return new Response(JSON.stringify({ tags: [tag(1, "Door")] }), {
        status: 200,
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<TapTags />);
    expect(await screen.findByText("Door")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Disable" }));
    expect(
      await screen.findByRole("button", { name: "Enable" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Rotate token" }));
    expect(await screen.findByRole("status")).toHaveTextContent("/tap/1?t=NEW");
  });

  it("creates a timer tag with its minutes", async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
      init?.method === "POST"
        ? new Response(
            JSON.stringify({
              tag: { ...tag(2, "Laundry"), action: "timer", timer_minutes: 55 },
              token: "T",
              path: "/tap/2?t=T",
            }),
            { status: 201 },
          )
        : new Response(JSON.stringify({ tags: [] }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<TapTags />);
    fireEvent.change(await screen.findByLabelText("Tag label"), {
      target: { value: "Laundry" },
    });
    fireEvent.change(screen.getByLabelText("Tag action"), {
      target: { value: "timer" },
    });
    fireEvent.change(screen.getByLabelText("Minutes"), {
      target: { value: "55" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create tag" }));
    expect(await screen.findByText(/timer, 55 min/)).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(([, i]) => i?.method === "POST");
    expect(JSON.parse(post![1]!.body as string)).toEqual({
      label: "Laundry",
      action: "timer",
      timer_minutes: 55,
    });
  });

  it("stays hidden when the hub refuses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("{}", { status: 404 })),
    );
    const r = render(<TapTags />);
    await vi.waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(r.container).toBeEmptyDOMElement();
  });
});
