import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Area } from "./Area";
import { PageData } from "./PageData";
import { docOf, fake, fakeHub, json, place, renderWith } from "./testHub";
import type { SectionMeta } from "./types";

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

async function show(area: string, metas: SectionMeta[], guest = false) {
  fakeHub({
    "/guest-mode": () => json({ active: guest, reason: guest ? "manual" : null, until: null }),
    "/ui/layout": () =>
      json({ version: 1, can_undo: false, doc: docOf({ [area]: metas.map((m) => place(m.id)) }, metas.map((m) => m.id)) }),
  });
  await renderWith(
    metas,
    <PageData needsToday={false}>
      <Area area={area} />
    </PageData>,
  );
}

describe("the Open link under a mini", () => {
  it("is left out for a section that opts out", async () => {
    await show("front:side", [fake("plain"), fake("quiet", { openLink: false })]);
    expect(await screen.findByText("quiet mini")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Label plain" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open Label quiet" })).toBeNull();
  });
});

describe("a section with a frame", () => {
  const framed = () => fake("brief", { frame: "brief-slot", private: true }, { use: () => ({ data: null, relevant: false }) });

  it("keeps its box in the main column before it has anything to show", async () => {
    await show("front:main", [framed()]);
    expect(document.querySelector(".brief-slot")).not.toBeNull();
    expect(document.querySelector('[data-slot="brief"]')).toBeNull();
  });

  it("keeps the empty box for a guest", async () => {
    await show("front:main", [framed()], true);
    expect(document.querySelector(".brief-slot")).toBeEmptyDOMElement();
  });

  it("has no box in the sidebar", async () => {
    await show("front:side", [framed()]);
    expect(document.querySelector(".brief-slot")).toBeNull();
  });
});
