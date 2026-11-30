import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Brief } from "../api/brief";
import { BriefCard } from "./BriefCard";

const OLD: Brief = {
  date: "2026-11-24",
  text: "Good morning\n2 events today",
  as_of: "2026-11-24T06:00:00+01:00",
};

const NEW: Brief = {
  ...OLD,
  text: "First up: 09:00 Standup.\n8 C, light rain.",
  sections: {
    lead: "First up: 09:00 Standup.",
    weather: {
      temperature_c: 8.4,
      condition: "light rain",
      wind_kmh: 12.2,
      high_c: 10.1,
      low_c: 4.6,
      hint: "umbrella",
    },
    schedule: [
      { time: "09:00", title: "Standup", kind: "event" },
      { time: null, title: "Holiday", kind: "event" },
      { time: null, title: "Buy milk", kind: "task" },
    ],
    heads_up: ["Birthday: Anna today."],
  },
};

describe("BriefCard", () => {
  it("shows the lead always and opens the details by click and keyboard", async () => {
    const user = userEvent.setup();
    render(<BriefCard brief={NEW} />);
    const toggle = screen.getByRole("button");
    expect(screen.getByText("First up: 09:00 Standup.")).toBeVisible();
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByText("09:00")).not.toBeVisible();
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByText(/8 °C, light rain, high 10 \/ low 5, wind 12 km\/h/),
    ).toBeVisible();
    expect(screen.getByText("Take an umbrella.")).toBeVisible();
    expect(screen.getByText("09:00")).toBeVisible();
    expect(screen.getByText("Standup")).toBeVisible();
    expect(screen.getAllByText("All day")).toHaveLength(2);
    expect(screen.getByText("Buy milk (task)")).toBeVisible();
    expect(screen.getByText("Birthday: Anna today.")).toBeVisible();
    toggle.focus();
    await user.keyboard("{Enter}");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });

  it("renders an old-shape answer (no sections) from its text", async () => {
    const user = userEvent.setup();
    render(<BriefCard brief={OLD} />);
    expect(screen.getByText("Good morning")).toBeVisible();
    expect(screen.getByText("2 events today")).not.toBeVisible();
    await user.click(screen.getByRole("button"));
    expect(screen.getByText("2 events today")).toBeVisible();
  });

  it("has no toggle when there is nothing but the lead", () => {
    render(<BriefCard brief={{ ...OLD, text: "Nothing planned today." }} />);
    expect(screen.getByText("Nothing planned today.")).toBeVisible();
    expect(screen.getByRole("button")).toBeDisabled();
  });

  it("renders nothing without a brief", () => {
    const { container } = render(<BriefCard brief={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing for empty text", () => {
    const { container } = render(
      <BriefCard brief={{ ...OLD, text: "  \n" }} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("shows no play button without audio", () => {
    render(<BriefCard brief={NEW} />);
    expect(
      screen.queryByRole("button", { name: "Play spoken brief" }),
    ).toBeNull();
  });

  it("plays today's file after a tap on the play button", async () => {
    const user = userEvent.setup();
    const audio_url = "/brief/audio/2026-11-24.mp3";
    const { container } = render(<BriefCard brief={{ ...NEW, audio_url }} />);
    expect(container.querySelector("audio")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Play spoken brief" }));
    const player = container.querySelector("audio");
    expect(player).not.toBeNull();
    expect(player).toHaveAttribute("src", audio_url);
    expect(
      screen.queryByRole("button", { name: "Play spoken brief" }),
    ).toBeNull();
  });
});
