import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { FiredTripwire } from "../api/tripwires";
import { TripwireNote } from "./TripwireNote";

const fired = (id: number, text: string): FiredTripwire => ({
  id,
  text,
  fired_at: "2026-12-03T10:00:00Z",
  fired_value: 12.5,
});

describe("TripwireNote", () => {
  it("renders nothing without fired tripwires", () => {
    const onShown = vi.fn();
    const a = render(<TripwireNote tripwires={undefined} onShown={onShown} />);
    expect(a.container).toBeEmptyDOMElement();
    const b = render(<TripwireNote tripwires={[]} onShown={onShown} />);
    expect(b.container).toBeEmptyDOMElement();
    expect(onShown).not.toHaveBeenCalled();
  });

  it("lists fired tripwires and reports each as shown once", () => {
    const onShown = vi.fn();
    const list = [fired(1, "Petrol cheap")];
    const { rerender } = render(<TripwireNote tripwires={list} onShown={onShown} />);
    expect(screen.getByText("You asked me to watch")).toBeInTheDocument();
    expect(screen.getByText(/Petrol cheap/)).toBeInTheDocument();
    rerender(<TripwireNote tripwires={[...list]} onShown={onShown} />);
    expect(onShown).toHaveBeenCalledTimes(1);
    expect(onShown).toHaveBeenCalledWith(1);
  });

  it("keeps showing a firing after the hub stops offering it", () => {
    const onShown = vi.fn();
    const { rerender } = render(<TripwireNote tripwires={[fired(1, "Petrol cheap")]} onShown={onShown} />);
    rerender(<TripwireNote tripwires={[]} onShown={onShown} />);
    expect(screen.getByText(/Petrol cheap/)).toBeInTheDocument();
    expect(onShown).toHaveBeenCalledTimes(1);
  });
});
