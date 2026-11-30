import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { readHidden } from "../api/nightShiftPrefs";
import NightShiftSettingsPage from "./NightShiftSettingsPage";
import { clearSourcePages, registerSourcePage } from "./registry";

beforeEach(() => {
  localStorage.clear();
  clearSourcePages();
  registerSourcePage({ id: "films", label: "Films", Page: () => null });
});

describe("NightShiftSettingsPage", () => {
  it("lists every group, all on by default", () => {
    render(<NightShiftSettingsPage />);
    for (const name of [/Shipped work/, /Hiccups/, /Films/]) expect(screen.getByRole("checkbox", { name })).toBeChecked();
  });

  it("stores a switched-off group and restores it", async () => {
    render(<NightShiftSettingsPage />);
    await userEvent.click(screen.getByRole("checkbox", { name: /Films/ }));
    expect(screen.getByRole("checkbox", { name: /Films/ })).not.toBeChecked();
    expect(readHidden().has("new:films")).toBe(true);
    await userEvent.click(screen.getByRole("checkbox", { name: /Films/ }));
    expect(readHidden().size).toBe(0);
  });
});
