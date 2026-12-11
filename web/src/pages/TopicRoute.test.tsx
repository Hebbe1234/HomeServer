import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { TOPICS } from "./topics";
import { TopicRoute } from "./TopicRoute";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.location.hash = "";
});

describe("TopicRoute", () => {
  it("renders the not-found page for an unknown id", () => {
    render(<TopicRoute id="nope" />);
    expect(screen.getByText("Page not found")).toBeInTheDocument();
  });

  it("shows the topic shell with a back link once its chunk loads", async () => {
    render(<TopicRoute id="outdoors" />);
    expect(await screen.findByRole("heading", { level: 1, name: "Outdoors" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Today/ })).toHaveAttribute("href", "#/");
  });

  it("shows a retry message when the chunk fails to load", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const topic = TOPICS.find((t) => t.id === "me")!;
    vi.spyOn(topic, "load").mockRejectedValue(new Error("chunk failed"));
    render(<TopicRoute id="me" />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/could not load/i);
    expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
  });
});

describe("topic pages in the app", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
  });

  it("opens a topic URL directly, without visiting the Day screen first", async () => {
    window.location.hash = "#/t/home";
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1, name: "Today & home" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Timeline")).toBeNull();
  });

  it("goes back to the Day screen on Escape", async () => {
    window.location.hash = "#/t/upkeep";
    render(<App />);
    await screen.findByRole("heading", { level: 1, name: "Housekeeping" });
    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(window.location.hash).toBe("#/");
  });

  it("shows the topic links on the Day screen above the sources row", () => {
    window.location.hash = "";
    render(<App />);
    expect(screen.getByRole("navigation", { name: "Topics" })).toBeInTheDocument();
  });
});
