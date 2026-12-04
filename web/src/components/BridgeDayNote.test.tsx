import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { BridgeDayNote } from "./BridgeDayNote";

const LINE = "Fri 14 May is a bridge day: take it off and get 4 days";

describe("BridgeDayNote", () => {
  it("shows the line when a bridge day is near", () => {
    render(<BridgeDayNote bridgeDays={{ line: LINE }} />);
    expect(screen.getByText(LINE)).toBeInTheDocument();
  });

  it("is hidden when no bridge day is within eight weeks", () => {
    const { container } = render(<BridgeDayNote bridgeDays={{ line: null }} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is hidden without an answer", () => {
    const { container } = render(<BridgeDayNote bridgeDays={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
