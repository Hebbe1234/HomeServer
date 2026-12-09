import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { SunPatch } from "../api/sunPatch";
import { SunPatchNote } from "./SunPatchNote";

const TEXT =
  "Sun in the kitchen 11:20-14:05, clear sky. Your calendar is free 12:00-13:00: coffee in the sun?";

describe("SunPatchNote", () => {
  it("shows the line when a free sunny patch exists", () => {
    render(<SunPatchNote sunPatch={{ status: "ok", text: TEXT }} />);
    expect(screen.getByText(TEXT)).toBeInTheDocument();
  });

  it("is hidden on a grey day or a busy calendar", () => {
    const grey: SunPatch = { status: "none", text: null };
    const busy: SunPatch = { status: "ok", text: null };
    expect(render(<SunPatchNote sunPatch={grey} />).container).toBeEmptyDOMElement();
    expect(render(<SunPatchNote sunPatch={busy} />).container).toBeEmptyDOMElement();
  });

  it("is hidden without an answer", () => {
    expect(render(<SunPatchNote sunPatch={null} />).container).toBeEmptyDOMElement();
  });
});
