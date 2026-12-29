import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Parcel } from "../api/parcels";
import { ParcelCard } from "./ParcelCard";

const NOW = new Date(2026, 11, 29, 10, 0);

function parcel(extra: Partial<Parcel> = {}): Parcel {
  return {
    id: 1,
    tracking_number: "RR1",
    carrier: null,
    label: "Shoes",
    status: "in_transit",
    status_text: "Left the sorting centre",
    eta: null,
    last_event_at: null,
    delivered_at: null,
    archived: false,
    created_at: "2026-12-20T10:00:00Z",
    ...extra,
  };
}

describe("ParcelCard", () => {
  it("renders nothing without an active parcel", () => {
    const { container } = render(
      <ParcelCard parcels={[parcel({ status: "delivered" }), parcel({ id: 2, archived: true })]} now={NOW} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing before the list has loaded", () => {
    const { container } = render(<ParcelCard parcels={null} now={NOW} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the count and the soonest ETA and links to /parcels", () => {
    render(
      <ParcelCard
        parcels={[
          parcel({ eta: "2026-12-31T12:00:00+01:00" }),
          parcel({ id: 2, label: "Book", eta: "2026-12-30T12:00:00+01:00" }),
          parcel({ id: 3, status: "delivered" }),
        ]}
        now={NOW}
      />,
    );
    expect(screen.getByRole("link", { name: /On its way/ })).toHaveAttribute("href", "#/parcels");
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getByText(/Next arrival 30 Dec/)).toBeInTheDocument();
  });

  it("highlights a parcel that is out for delivery", () => {
    render(<ParcelCard parcels={[parcel({ status: "out_for_delivery", label: "Shoes" })]} now={NOW} />);
    const line = screen.getByText("Out for delivery today: Shoes");
    expect(line).toHaveClass("parcels-out");
  });
});
