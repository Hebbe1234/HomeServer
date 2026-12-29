import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { topicHref } from "./route";
import { BUILTIN_PAGES } from "./sections/pages";
import { fakeHub, settle } from "./sections/testHub";

const own = BUILTIN_PAGES.filter((p) => p.href !== topicHref(p.id)).map((p) => p.id);
const topics = BUILTIN_PAGES.filter((p) => p.href === topicHref(p.id)).map((p) => [p.id, p.label]);

async function open(hash: string) {
  fakeHub();
  window.location.hash = hash;
  render(<App />);
  for (let i = 0; i < 3; i++) await settle();
}

afterEach(() => {
  window.location.hash = "";
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("#/t/<id>", () => {
  it("covers the pages meant", () => {
    expect(own).toEqual(expect.arrayContaining(["engine", "meals", "away-details", "admin", "backlog", "media"]));
  });

  it.each(own)("has no page for %s, which has its own address", async (id) => {
    await open(topicHref(id));
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  });

  it.each(topics)("still shows the topic page %s", async (id, label) => {
    await open(topicHref(id!));
    expect(screen.getByRole("heading", { level: 1, name: label })).toBeInTheDocument();
  });
});
