import { beforeEach, describe, expect, it } from "vitest";

import { clearSourcePages, getSourcePage, listSourcePages, registerSourcePage } from "./registry";

beforeEach(clearSourcePages);

describe("source page registry", () => {
  it("finds a registered page by id and returns undefined otherwise", () => {
    const Page = () => null;
    registerSourcePage({ id: "films", label: "Films", Page, count: () => 3, entry: "badge" });
    expect(getSourcePage("films")?.label).toBe("Films");
    expect(getSourcePage("films")?.count?.()).toBe(3);
    expect(getSourcePage("nope")).toBeUndefined();
    expect(listSourcePages()).toHaveLength(1);
  });
});
