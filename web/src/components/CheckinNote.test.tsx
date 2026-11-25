import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { Checkin } from "../api/checkin";
import { CheckinNote } from "./CheckinNote";

const SAVED: Checkin = { date: "2026-11-25", mood: 3, energy: 4, note: null };

async function answer(user: ReturnType<typeof userEvent.setup>, mood: number, energy: number) {
  await user.click(screen.getByRole("radio", { name: `Mood ${mood}` }));
  await user.click(screen.getByRole("radio", { name: `Energy ${energy}` }));
}

describe("CheckinNote", () => {
  it("shows the empty form with two rows of five", () => {
    render(<CheckinNote today={null} save={vi.fn()} />);
    expect(screen.getByRole("heading", { name: "How was today?" })).toBeInTheDocument();
    expect(screen.getAllByRole("radio")).toHaveLength(10);
    expect(screen.getByRole("textbox")).toHaveAttribute("maxlength", "200");
  });

  it("keeps Save disabled until both are chosen", async () => {
    const user = userEvent.setup();
    render(<CheckinNote today={null} save={vi.fn()} />);
    const button = screen.getByRole("button", { name: "Save" });
    expect(button).toBeDisabled();
    await user.click(screen.getByRole("radio", { name: "Mood 3" }));
    expect(button).toBeDisabled();
    await user.click(screen.getByRole("radio", { name: "Energy 4" }));
    expect(button).toBeEnabled();
  });

  it("submits mood and energy, then shows the answer", async () => {
    const user = userEvent.setup();
    const save = vi.fn(async () => SAVED);
    render(<CheckinNote today={null} save={save} />);
    await answer(user, 3, 4);
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(save).toHaveBeenCalledWith({ mood: 3, energy: 4 });
    expect(await screen.findByText(/Mood 3\/5/)).toBeInTheDocument();
    expect(screen.getByText(/Energy 4\/5/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "edit" })).toBeInTheDocument();
    expect(screen.queryAllByRole("radio")).toHaveLength(0);
  });

  it("sends a trimmed note when one is written", async () => {
    const user = userEvent.setup();
    const save = vi.fn(async () => ({ ...SAVED, note: "good walk" }));
    render(<CheckinNote today={null} save={save} />);
    await answer(user, 3, 4);
    await user.type(screen.getByRole("textbox"), "  good walk ");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(save).toHaveBeenCalledWith({ mood: 3, energy: 4, note: "good walk" });
    expect(await screen.findByText("good walk")).toBeInTheDocument();
  });

  it("shows an existing answer with an edit button", () => {
    render(<CheckinNote today={{ ...SAVED, note: "fine" }} save={vi.fn()} />);
    expect(screen.getByText(/Mood 3\/5/)).toBeInTheDocument();
    expect(screen.getByText("fine")).toBeInTheDocument();
    expect(screen.queryByRole("radio")).toBeNull();
  });

  it("edit reopens the form prefilled and saving overwrites", async () => {
    const user = userEvent.setup();
    const save = vi.fn(async () => ({ ...SAVED, mood: 5 }));
    render(<CheckinNote today={{ ...SAVED, note: "fine" }} save={save} />);
    await user.click(screen.getByRole("button", { name: "edit" }));
    expect(screen.getByRole("radio", { name: "Mood 3" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Energy 4" })).toBeChecked();
    expect(screen.getByRole("textbox")).toHaveValue("fine");
    await user.click(screen.getByRole("radio", { name: "Mood 5" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(save).toHaveBeenCalledWith({ mood: 5, energy: 4, note: "fine" });
    expect(await screen.findByText(/Mood 5\/5/)).toBeInTheDocument();
  });

  it("keeps the input and shows an inline error when saving fails, without logging the note", async () => {
    const user = userEvent.setup();
    const spies = (["log", "warn", "error", "info", "debug"] as const).map((m) =>
      vi.spyOn(console, m).mockImplementation(() => {}),
    );
    const save = vi.fn().mockRejectedValueOnce(new Error("HTTP 503")).mockResolvedValue(SAVED);
    render(<CheckinNote today={null} save={save} />);
    await answer(user, 3, 4);
    await user.type(screen.getByRole("textbox"), "private words");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not save/);
    expect(screen.getByRole("textbox")).toHaveValue("private words");
    expect(screen.getByRole("radio", { name: "Mood 3" })).toBeChecked();
    for (const spy of spies) expect(spy).not.toHaveBeenCalled();
    spies.forEach((s) => s.mockRestore());
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(screen.getByText(/Mood 3\/5/)).toBeInTheDocument();
  });
});
