import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { GuestChip } from "./GuestChip";

describe("GuestChip", () => {
  it("offers Guests when off and asks to turn on", async () => {
    const toggle = vi.fn(async () => {});
    render(<GuestChip active={false} toggle={toggle} />);
    await userEvent.click(screen.getByRole("button", { name: "Guests" }));
    expect(toggle).toHaveBeenCalledWith(true);
  });

  it("offers Guests: off when on and asks to turn off", async () => {
    const toggle = vi.fn(async () => {});
    render(<GuestChip active toggle={toggle} />);
    await userEvent.click(screen.getByRole("button", { name: "Guests: off" }));
    expect(toggle).toHaveBeenCalledWith(false);
  });

  it("says so when the hub does not answer", async () => {
    const toggle = vi.fn(async () => {
      throw new Error("down");
    });
    render(<GuestChip active={false} toggle={toggle} />);
    await userEvent.click(screen.getByRole("button", { name: "Guests" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not change guest mode");
  });
});
