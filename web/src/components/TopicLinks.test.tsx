import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { TopicLinks } from "./TopicLinks";

describe("TopicLinks", () => {
  it("renders the topic links and the media link with the right hrefs", () => {
    render(<TopicLinks />);
    const nav = screen.getByRole("navigation", { name: "Topics" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["Today & home", "#/t/home"],
      ["Outdoors", "#/t/outdoors"],
      ["Me", "#/t/me"],
      ["Housekeeping", "#/t/upkeep"],
      ["Media", "#/media"],
    ]);
  });
});
