import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { clearSourcePages, registerSourcePage } from "./pages/registry";

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
  clearSourcePages();
  registerSourcePage({ id: "films", label: "Films", Page: () => <p>films page</p> });
});
afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

function go(hash: string) {
  act(() => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}

describe("App routing", () => {
  it("switches between Day, a source page and not-found", () => {
    render(<App />);
    expect(screen.getByLabelText("Timeline")).toBeInTheDocument();
    go("#/s/films");
    expect(screen.getByText("films page")).toBeInTheDocument();
    expect(screen.queryByLabelText("Timeline")).toBeNull();
    go("#/s/unknown");
    expect(screen.getByText("Page not found")).toBeInTheDocument();
    go("#/");
    expect(screen.getByLabelText("Timeline")).toBeInTheDocument();
  });

  it("stores seenAt when a source page opens, but not for an unknown page", () => {
    localStorage.clear();
    render(<App />);
    go("#/s/unknown");
    expect(localStorage.getItem("source-seen:unknown")).toBeNull();
    go("#/s/films");
    expect(localStorage.getItem("source-seen:films")).not.toBeNull();
  });
});
