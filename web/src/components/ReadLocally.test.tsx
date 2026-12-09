import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ReadLocally } from "./ReadLocally";

describe("ReadLocally", () => {
  it("links to the local article", () => {
    render(<ReadLocally url="http://kiwix/content/x/Aalborg" />);
    const link = screen.getByRole("link", { name: "Read locally" });
    expect(link.getAttribute("href")).toBe("http://kiwix/content/x/Aalborg");
  });

  it("renders nothing without a url", () => {
    for (const url of [undefined, null, ""]) {
      const { container } = render(<ReadLocally url={url} />);
      expect(container).toBeEmptyDOMElement();
    }
  });
});
