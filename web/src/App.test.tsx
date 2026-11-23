import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "./App";

afterEach(() => vi.unstubAllGlobals());

describe("App placeholder", () => {
  it("shows the title and the browser it runs in", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    render(<App />);
    expect(screen.getByRole("heading", { name: "HomeServer" })).toBeInTheDocument();
    expect(screen.getByText(navigator.userAgent)).toBeInTheDocument();
  });

  it("says the hub is reachable when /health answers ok", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response('{"status":"ok","db":"up"}')));
    render(<App />);
    expect(await screen.findByText("Hub reachable")).toBeInTheDocument();
  });

  it("says the hub cannot be reached when the request fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("offline"))));
    render(<App />);
    expect(await screen.findByText("Can't reach the hub")).toBeInTheDocument();
  });

  it("does not claim the hub is fine when /health answers with an error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("boom", { status: 503 })));
    render(<App />);
    expect(await screen.findByText("Can't reach the hub")).toBeInTheDocument();
  });
});
