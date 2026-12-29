import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Parcel } from "../api/parcels";
import ParcelsPage from "./ParcelsPage";

function parcel(extra: Partial<Parcel> = {}): Parcel {
  return {
    id: 1,
    tracking_number: "RR1",
    carrier: null,
    label: "Shoes",
    status: "in_transit",
    status_text: "Left the sorting centre",
    eta: "2026-12-30T12:00:00+01:00",
    last_event_at: "2026-12-29T08:30:00+01:00",
    delivered_at: null,
    archived: false,
    created_at: "2026-12-20T10:00:00Z",
    ...extra,
  };
}

let list: Parcel[];
let calls: { method: string; url: string; body?: string }[];

function stub() {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ method, url, body: init?.body as string | undefined });
      if (method === "POST") {
        list = [...list, parcel({ id: 9, tracking_number: "NEW1", label: "Book" })];
        return new Response(JSON.stringify(list[list.length - 1]), { status: 201 });
      }
      if (method === "DELETE") {
        list = list.filter((p) => !url.endsWith(`/${p.id}`));
        return new Response(null, { status: 204 });
      }
      return new Response(JSON.stringify(list));
    }),
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("ParcelsPage", () => {
  it("lists active parcels with label, status, ETA and last event, and folds delivered ones", async () => {
    list = [parcel(), parcel({ id: 2, label: "Old book", status: "delivered", status_text: "Delivered to the door", eta: null, last_event_at: null, delivered_at: "2026-12-10T10:00:00Z" })];
    stub();
    render(<ParcelsPage />);
    expect(await screen.findByText("Shoes")).toBeInTheDocument();
    expect(screen.getByText("Left the sorting centre")).toBeInTheDocument();
    expect(screen.getByText(/ETA 30 Dec/)).toBeInTheDocument();
    expect(screen.getByText(/Last event 29 Dec 08:30/)).toBeInTheDocument();
    const details = screen.getByText(/Delivered \(1\)/).closest("details");
    expect(details).not.toHaveAttribute("open");
    expect(details).toHaveTextContent("Old book");
  });

  it("posts the form and refreshes the list", async () => {
    list = [];
    stub();
    render(<ParcelsPage />);
    await screen.findByText("No parcels on their way");
    await userEvent.type(screen.getByLabelText("Tracking number"), "NEW1");
    await userEvent.type(screen.getByLabelText("Label"), "Book");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByText("Book")).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST");
    expect(JSON.parse(post?.body ?? "{}")).toEqual({ number: "NEW1", label: "Book" });
  });

  it("shows the hub's refusal of a duplicate", async () => {
    list = [];
    stub();
    vi.stubGlobal("fetch", vi.fn(async (_u: string, init?: RequestInit) =>
      init?.method === "POST" ? new Response("{}", { status: 409 }) : new Response("[]")));
    render(<ParcelsPage />);
    await screen.findByText("No parcels on their way");
    await userEvent.type(screen.getByLabelText("Tracking number"), "X");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already followed");
  });

  it("deletes a parcel", async () => {
    list = [parcel()];
    stub();
    render(<ParcelsPage />);
    await screen.findByText("Shoes");
    fireEvent.click(screen.getByRole("button", { name: "Delete Shoes" }));
    await waitFor(() => expect(screen.queryByText("Shoes")).toBeNull());
    expect(calls.some((c) => c.method === "DELETE" && c.url === "/parcels/1")).toBe(true);
  });
});
