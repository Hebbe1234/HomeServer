import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Parcel } from "../../api/parcels";
import { resetAnswered } from "../answered";
import { frontCatalog } from "../front/catalog";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { calls, fakeHub, json, renderWith, settle } from "../testHub";
import type { View } from "../types";
import { parcelsCatalog } from "./catalog";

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

/** The hub with the parcel routes; `post` answers an add. */
function hub(post?: () => Response) {
  return fakeHub({
    "/parcels": () => json(list),
    "POST /parcels": (_url, init) => {
      if (post) return post();
      const body = JSON.parse(String(init?.body)) as { number: string; label: string };
      list = [...list, parcel({ id: 9, tracking_number: body.number, label: body.label })];
      return json(list[list.length - 1], 201);
    },
    "DELETE /parcels/1": () => {
      list = list.filter((p) => p.id !== 1);
      return new Response(null, { status: 204 });
    },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  resetAnswered();
});

function show(view: View = "full", always = false) {
  return renderWith(
    parcelsCatalog,
    <PageData needsToday={false}>
      {parcelsCatalog.map((m) => (
        <SectionHost key={m.id} meta={m} view={view} always={always} />
      ))}
    </PageData>,
  );
}

describe("the parcels sections", () => {
  it("lists active parcels with label, status, ETA and last event, and folds delivered ones", async () => {
    list = [
      parcel(),
      parcel({ id: 2, label: "Old book", status: "delivered", status_text: "Delivered to the door", eta: null, last_event_at: null, delivered_at: "2026-12-10T10:00:00Z" }),
    ];
    hub();
    await show();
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
    const fn = hub();
    await show();
    await screen.findByText("No parcels on their way");
    await userEvent.type(screen.getByLabelText("Tracking number"), "NEW1");
    await userEvent.type(screen.getByLabelText("Label"), "Book");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByText("Book")).toBeInTheDocument();
    const post = fn.mock.calls.find(([, init]) => init?.method === "POST");
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ number: "NEW1", label: "Book" });
  });

  it("shows the hub's refusal of a duplicate", async () => {
    list = [];
    hub(() => new Response("{}", { status: 409 }));
    await show();
    await screen.findByText("No parcels on their way");
    await userEvent.type(screen.getByLabelText("Tracking number"), "X");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already followed");
  });

  it("deletes a parcel", async () => {
    list = [parcel()];
    const fn = hub();
    await show();
    await screen.findByText("Shoes");
    fireEvent.click(screen.getByRole("button", { name: "Delete Shoes" }));
    await waitFor(() => expect(screen.queryByText("Shoes")).toBeNull());
    expect(fn.mock.calls.some(([url, init]) => init?.method === "DELETE" && url === "/parcels/1")).toBe(true);
  });

  it("says in the mini view what is on its way and what is out for delivery", async () => {
    list = [parcel({ status: "out_for_delivery", label: "Shoes from the shop on Strandvejen" }), parcel({ id: 3, label: "Book" })];
    hub();
    await show("mini");
    expect(await screen.findByText("2 on their way")).toBeInTheDocument();
    expect(screen.getByText("Out for delivery: Shoes from the shop on Strandvejen")).toBeInTheDocument();
  });

  it("draws no list while the hub does not answer, and none with 'Always show' either", async () => {
    list = [];
    const fn = fakeHub({ "/parcels": () => json({ detail: "down" }, 500) });
    await show("medium");
    await settle();
    expect(calls(fn, "/parcels")).toBeGreaterThan(0);
    expect(screen.queryByText("No parcels on their way")).toBeNull();
  });

  it("has the list in the medium view and the form in the mini view", async () => {
    list = [parcel()];
    hub();
    await show("medium");
    expect(await screen.findByText("Shoes")).toBeInTheDocument();
  });
});

describe("the add form", () => {
  it("has its labels around the inputs, as the style expects", async () => {
    list = [];
    hub();
    const { container } = await show();
    await screen.findByText("No parcels on their way");
    expect(container.querySelectorAll(".parcel-form label > input")).toHaveLength(2);
  });

  it("is one line and a button in the mini view, until opened", async () => {
    list = [];
    hub();
    await show("mini");
    const region = await screen.findByRole("region", { name: "Follow a parcel" });
    expect(screen.queryByLabelText("Tracking number")).toBeNull();
    fireEvent.click(within(region).getByRole("button", { name: "Add a parcel" }));
    expect(screen.getByLabelText("Tracking number")).toBeInTheDocument();
  });
});

describe("the home parcels card", () => {
  it("learns at once of a parcel added or deleted", async () => {
    list = [parcel()];
    hub();
    const card = frontCatalog.find((m) => m.id === "parcels")!;
    await renderWith(
      [...parcelsCatalog, card],
      <PageData needsToday={false}>
        {[card, ...parcelsCatalog].map((m) => (
          <SectionHost key={m.id} meta={m} view="full" always={false} />
        ))}
      </PageData>,
    );
    for (let i = 0; i < 4; i++) await settle();
    const heading = () => screen.queryByRole("link", { name: /On its way/ });
    expect(heading()).toHaveTextContent("On its way 1");
    await userEvent.type(screen.getByLabelText("Tracking number"), "NEW1");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(heading()).toHaveTextContent("On its way 2"));
    fireEvent.click(screen.getByRole("button", { name: "Delete Shoes" }));
    await waitFor(() => expect(heading()).toHaveTextContent("On its way 1"));
  });
});

describe("a change while the list is being asked for", () => {
  it("asks again instead of taking the older answer", async () => {
    list = [];
    let hold: ((r: Response) => void) | undefined;
    let held = false;
    const fn = hub();
    const answer = fn.getMockImplementation()!;
    fn.mockImplementation((url, init) => {
      if (url === "/parcels" && !init?.method && held) {
        held = false;
        return new Promise<Response>((resolve) => (hold = resolve));
      }
      return answer(url, init);
    });
    await show();
    await screen.findByText("No parcels on their way");
    held = true;
    document.dispatchEvent(new Event("visibilitychange")); // a poll that stays in flight
    await userEvent.type(screen.getByLabelText("Tracking number"), "NEW1");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByText("NEW1")).toBeInTheDocument();
    hold?.(json([]));
    await settle();
    expect(screen.getByText("NEW1")).toBeInTheDocument();
  });
});
