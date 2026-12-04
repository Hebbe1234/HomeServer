import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Fjord } from "../api/fjord";
import { FjordNote } from "./FjordNote";

const LINE = "High water in the fjord: +112 cm at Alborg Ost";
const base: Fjord = { status: "ok", level_cm: 112, unusual: true, line: LINE };

describe("FjordNote", () => {
  it("shows the line when the level is unusual", () => {
    render(<FjordNote fjord={base} />);
    expect(screen.getByText(LINE)).toBeInTheDocument();
  });

  it("is absent when the level is normal", () => {
    const { container } = render(<FjordNote fjord={{ ...base, level_cm: 20, unusual: false, line: null }} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is absent when the data is stale, unknown or missing", () => {
    expect(render(<FjordNote fjord={{ ...base, status: "stale" }} />).container).toBeEmptyDOMElement();
    expect(render(<FjordNote fjord={{ ...base, status: "unknown" }} />).container).toBeEmptyDOMElement();
    expect(render(<FjordNote fjord={null} />).container).toBeEmptyDOMElement();
  });
});
