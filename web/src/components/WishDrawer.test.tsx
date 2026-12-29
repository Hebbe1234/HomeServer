import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { daysLeft, type Wish, type Wishes } from "../api/coolingOff";
import { WishDrawer } from "./WishDrawer";

function wish(over: Partial<Wish> = {}): Wish {
  return { id: 1, name: "Kindle", price: 1099, link: null, decide_on: "2026-12-18", due: false, outcome: null, ...over };
}

function drawer(open: Wish[], saved = 0): Wishes {
  return { cooling_off_days: 14, saved_total: saved, open, decided: [] };
}

const props = { today: "2026-12-04", add: vi.fn(async () => wish()), answer: vi.fn(async () => wish()), refresh: vi.fn() };

describe("daysLeft", () => {
  it("counts whole days and goes negative past the date", () => {
    expect(daysLeft("2026-12-18", "2026-12-04")).toBe(14);
    expect(daysLeft("2027-01-02", "2026-12-31")).toBe(2);
    expect(daysLeft("2026-12-01", "2026-12-04")).toBe(-3);
  });
});

describe("WishDrawer", () => {
  it("renders nothing until the hub has answered", () => {
    const { container } = render(<WishDrawer wishes={null} {...props} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("lists open items with days left and a due marker, and the saved total", () => {
    render(
      <WishDrawer
        wishes={drawer([wish(), wish({ id: 2, name: "Lamp", price: 300, due: true, decide_on: "2026-12-01" })], 2400)}
        {...props}
      />,
    );
    expect(screen.getByText("Kindle · 14 days left")).toBeInTheDocument();
    expect(screen.getByText("Lamp · due")).toBeInTheDocument();
    expect(screen.getByLabelText("Saved by waiting")).toHaveTextContent(/2\.400/);
  });

  it("says the drawer is empty and hides a zero saved total", () => {
    render(<WishDrawer wishes={drawer([])} {...props} />);
    expect(screen.getByText("Nothing in the drawer")).toBeInTheDocument();
    expect(screen.queryByLabelText("Saved by waiting")).toBeNull();
  });

  it("adds from the section and reloads", async () => {
    const add = vi.fn(async () => wish());
    const refresh = vi.fn();
    render(<WishDrawer wishes={drawer([])} today="2026-12-04" answer={props.answer} add={add} refresh={refresh} />);
    fireEvent.click(screen.getByRole("button", { name: "I want this" }));
    fireEvent.change(screen.getByLabelText("What do you want?"), { target: { value: "Lamp" } });
    fireEvent.change(screen.getByLabelText("Price in kr"), { target: { value: "300" } });
    fireEvent.click(screen.getByRole("button", { name: "Park it" }));
    await waitFor(() => expect(refresh).toHaveBeenCalled());
    expect(add).toHaveBeenCalledWith({ name: "Lamp", price: 300 });
  });

  it("puts a due item off for another period, only due ones", async () => {
    const answer = vi.fn(async () => wish());
    const refresh = vi.fn();
    render(
      <WishDrawer
        wishes={drawer([wish(), wish({ id: 2, name: "Lamp", due: true })])}
        {...props}
        answer={answer}
        refresh={refresh}
      />,
    );
    expect(screen.queryByRole("button", { name: "Put off Kindle 14 days" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Put off Lamp 14 days" }));
    await waitFor(() => expect(refresh).toHaveBeenCalled());
    expect(answer).toHaveBeenCalledWith(2, "wait");
  });

  it("says so when putting off fails, and lets you retry", async () => {
    const answer = vi.fn(async (): Promise<Wish> => Promise.reject(new Error("down")));
    render(<WishDrawer wishes={drawer([wish({ due: true })])} {...props} answer={answer} />);
    const button = screen.getByRole("button", { name: "Put off Kindle 14 days" });
    fireEvent.click(button);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save");
    expect(button).toBeEnabled();
  });
});

