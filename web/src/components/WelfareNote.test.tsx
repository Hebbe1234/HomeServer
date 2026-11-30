import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { WelfareStatus } from "../api/welfare";
import { WelfareNote } from "./WelfareNote";

const status = (over: Partial<WelfareStatus>): WelfareStatus => ({
  enabled: true,
  state: "nudge",
  hours_since_last_sign: 40,
  ...over,
});

describe("WelfareNote", () => {
  it("shows the card with one button while nudging", () => {
    render(<WelfareNote welfare={status({})} confirm={vi.fn()} />);
    expect(screen.getByText("Are you OK?")).toBeInTheDocument();
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });

  it.each([
    ["ok", true],
    ["alert", true],
    ["nudge", false],
  ] as const)("renders nothing for state %s, enabled=%s", (state, enabled) => {
    const { container } = render(
      <WelfareNote welfare={status({ state, enabled })} confirm={vi.fn()} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("tapping confirms and the card disappears", async () => {
    const user = userEvent.setup();
    const confirm = vi.fn(async () => status({ state: "ok" }));
    const { container } = render(
      <WelfareNote welfare={status({})} confirm={confirm} />,
    );
    await user.click(screen.getByRole("button", { name: "I'm fine" }));
    expect(confirm).toHaveBeenCalledOnce();
    expect(container).toBeEmptyDOMElement();
  });

  it("keeps the card and says so when the hub cannot be reached", async () => {
    const user = userEvent.setup();
    render(
      <WelfareNote
        welfare={status({})}
        confirm={vi.fn(async () => Promise.reject(new Error("x")))}
      />,
    );
    await user.click(screen.getByRole("button", { name: "I'm fine" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "I'm fine" })).toBeEnabled();
  });
});
