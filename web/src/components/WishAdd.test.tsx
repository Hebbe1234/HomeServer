import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { WishAdd } from "./WishAdd";

function fill(name: string, price: string) {
  fireEvent.click(screen.getByRole("button", { name: "I want this" }));
  fireEvent.change(screen.getByLabelText("What do you want?"), { target: { value: name } });
  fireEvent.change(screen.getByLabelText("Price in kr"), { target: { value: price } });
}

describe("WishAdd", () => {
  it("adds an item from the one-line form and reports it", async () => {
    const add = vi.fn(async () => ({}) as never);
    const onAdded = vi.fn();
    render(<WishAdd add={add} onAdded={onAdded} />);
    fireEvent.click(screen.getByRole("button", { name: "I want this" }));
    expect(screen.getByRole("button", { name: "Park it" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("What do you want?"), { target: { value: " Kindle " } });
    fireEvent.change(screen.getByLabelText("Price in kr"), { target: { value: "1099" } });
    fireEvent.click(screen.getByRole("button", { name: "Park it" }));
    await waitFor(() => expect(add).toHaveBeenCalledWith({ name: "Kindle", price: 1099 }));
    await waitFor(() => expect(onAdded).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: "I want this" })).toBeInTheDocument();
  });

  it("keeps the input and says so when saving fails", async () => {
    const add = vi.fn(async () => {
      throw new Error("down");
    });
    render(<WishAdd add={add} onAdded={vi.fn()} />);
    fill("Lamp", "50");
    fireEvent.click(screen.getByRole("button", { name: "Park it" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save");
    expect(screen.getByLabelText("What do you want?")).toHaveValue("Lamp");
  });
});
