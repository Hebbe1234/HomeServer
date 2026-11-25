import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

const css = readFileSync("src/styles.css", "utf8"); // vitest runs from web/

describe("scroll stability on phones (CSS contract, #430)", () => {
  it("sizes the screen by the small viewport, which does not change while the URL bar collapses", () => {
    const screen = (css.match(/\.screen\s*\{[^}]*\}/)?.[0] ?? "").replace(/\/\*[\s\S]*?\*\//g, "");
    expect(screen).toMatch(/min-height:\s*100svh/);
    expect(screen).not.toMatch(/dvh/);
  });

  it("clips horizontal overflow instead of making the body a scroll container", () => {
    const body = css.match(/\nbody\s*\{[^}]*\}/)?.[0] ?? "";
    expect(body).toMatch(/overflow-x:\s*clip/);
    expect(body).not.toMatch(/overflow-x:\s*hidden/);
  });
});
