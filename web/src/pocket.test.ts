import { describe, expect, it } from "vitest";

import type { Pocket } from "./api/pocket";
import { inPocketWindow } from "./pocket";

const pocket: Pocket = {
  items: [{ kind: "always", text: "Keys", reason: "always carry" }],
  leave_by: "2026-12-10T08:00:00+01:00",
  show_from: "2026-12-10T07:15:00+01:00",
  return_time: "2026-12-10T17:00:00+01:00",
  leave_by_source: "presence",
  return_time_source: "fallback",
};
const at = (iso: string) => new Date(iso);

describe("inPocketWindow", () => {
  it("is false before show_from", () => {
    expect(inPocketWindow(pocket, at("2026-12-10T07:14:59+01:00"))).toBe(false);
  });
  it("is true from show_from up to departure", () => {
    expect(inPocketWindow(pocket, at("2026-12-10T07:15:00+01:00"))).toBe(true);
    expect(inPocketWindow(pocket, at("2026-12-10T07:59:59+01:00"))).toBe(true);
  });
  it("is false at and after departure", () => {
    expect(inPocketWindow(pocket, at("2026-12-10T08:00:00+01:00"))).toBe(false);
    expect(inPocketWindow(pocket, at("2026-12-10T12:00:00+01:00"))).toBe(false);
  });
  it("is false without items or data", () => {
    expect(inPocketWindow({ ...pocket, items: [] }, at("2026-12-10T07:30:00+01:00"))).toBe(false);
    expect(inPocketWindow(null, at("2026-12-10T07:30:00+01:00"))).toBe(false);
  });
  it("is false for unparseable times", () => {
    expect(inPocketWindow({ ...pocket, leave_by: "x" }, at("2026-12-10T07:30:00+01:00"))).toBe(false);
  });
});
