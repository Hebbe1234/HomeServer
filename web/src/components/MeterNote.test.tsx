import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Meter } from "../api/meter";
import { MeterNote } from "./MeterNote";

const LINE = "Electricity: month ends about 1,240 kr, 90 kr over last January";
const base: Meter = { status: "ok", weak_fit: false, forecast_month_dkk: 1240, line: LINE };

describe("MeterNote", () => {
  it("shows the line when the hub sends one", () => {
    render(<MeterNote meter={base} />);
    expect(screen.getByText(LINE)).toBeInTheDocument();
  });

  it("is absent when the forecast is within the threshold (no line)", () => {
    expect(render(<MeterNote meter={{ ...base, line: null }} />).container).toBeEmptyDOMElement();
  });

  it("is absent on a weak fit", () => {
    expect(render(<MeterNote meter={{ ...base, weak_fit: true }} />).container).toBeEmptyDOMElement();
  });

  it("is absent without enough data, on errors and before the answer", () => {
    const empty: Meter = { status: "insufficient_data", weak_fit: null, forecast_month_dkk: null, line: null };
    expect(render(<MeterNote meter={empty} />).container).toBeEmptyDOMElement();
    expect(render(<MeterNote meter={null} />).container).toBeEmptyDOMElement();
  });
});
