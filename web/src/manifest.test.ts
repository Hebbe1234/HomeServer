import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const manifest = JSON.parse(
  readFileSync(resolve(__dirname, "../public/manifest.webmanifest"), "utf8"),
);

describe("web manifest", () => {
  it("is installable", () => {
    expect(manifest.name).toBe("HomeServer");
    expect(manifest.start_url).toBe("/");
    expect(manifest.display).toBe("standalone");
    expect(manifest.icons.length).toBeGreaterThan(0);
  });

  it("declares a share target posting title, text and url to /share", () => {
    expect(manifest.share_target).toEqual({
      action: "/share",
      method: "POST",
      enctype: "application/x-www-form-urlencoded",
      params: { title: "title", text: "text", url: "url" },
    });
  });

  it("is linked from index.html", () => {
    const html = readFileSync(resolve(__dirname, "../index.html"), "utf8");
    expect(html).toContain('rel="manifest" href="/manifest.webmanifest"');
  });
});
