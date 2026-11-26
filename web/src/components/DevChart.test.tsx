import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { DevActivityDay } from "../api/devActivity";
import { DevChart } from "./DevChart";

const history: DevActivityDay[] = [
  { day: "2026-11-20", backlog: 10, ideas: 5, merged_24h: 1, merged_total: null },
  { day: "2026-11-21", backlog: 12, ideas: 6, merged_24h: 3, merged_total: null },
  { day: "2026-11-22", backlog: 14, ideas: 7, merged_24h: 0, merged_total: null },
];

function setup() {
  const view = render(<DevChart history={history} />);
  const svg = view.container.querySelector("svg") as SVGSVGElement;
  // jsdom has no layout: pretend the chart is 300px wide at the left edge of the page.
  svg.getBoundingClientRect = () =>
    ({
      left: 0,
      top: 0,
      width: 300,
      height: 100,
      right: 300,
      bottom: 100,
    }) as DOMRect;
  return { svg, ...view };
}

describe("DevChart readout", () => {
  it("shows the exact numbers for the day under the pointer", () => {
    const { svg } = setup();
    expect(screen.queryByTestId("dc-readout")).toBeNull();
    fireEvent.pointerMove(svg, { clientX: 150 }); // middle point = second day
    const readout = screen.getByTestId("dc-readout");
    expect(readout).toHaveTextContent("2026-11-21");
    expect(readout).toHaveTextContent("Backlog 12");
    expect(readout).toHaveTextContent("Ideas 6");
    expect(readout).toHaveTextContent("Merged 3");
  });

  it("snaps to the nearest day and follows the pointer", () => {
    const { svg } = setup();
    fireEvent.pointerMove(svg, { clientX: 10 });
    expect(screen.getByTestId("dc-readout")).toHaveTextContent("2026-11-20");
    fireEvent.pointerMove(svg, { clientX: 290 });
    expect(screen.getByTestId("dc-readout")).toHaveTextContent("2026-11-22");
  });

  it("hides again when the pointer leaves", () => {
    const { svg } = setup();
    fireEvent.pointerMove(svg, { clientX: 150 });
    fireEvent.pointerLeave(svg);
    expect(screen.queryByTestId("dc-readout")).toBeNull();
  });

  it("keeps a clicked point pinned after the pointer leaves, until clicked again", () => {
    const { svg } = setup();
    fireEvent.click(svg, { clientX: 290 });
    fireEvent.pointerLeave(svg);
    expect(screen.getByTestId("dc-readout")).toHaveTextContent("2026-11-22");
    fireEvent.pointerMove(svg, { clientX: 10 }); // hovering previews another day
    expect(screen.getByTestId("dc-readout")).toHaveTextContent("2026-11-20");
    fireEvent.pointerLeave(svg);
    expect(screen.getByTestId("dc-readout")).toHaveTextContent("2026-11-22");
    fireEvent.click(svg, { clientX: 290 }); // same point again unpins
    fireEvent.pointerLeave(svg);
    expect(screen.queryByTestId("dc-readout")).toBeNull();
  });

  it("can be driven with the arrow keys", () => {
    const { svg } = setup();
    fireEvent.keyDown(svg, { key: "ArrowRight" });
    expect(screen.getByTestId("dc-readout")).toHaveTextContent("2026-11-20");
    fireEvent.keyDown(svg, { key: "ArrowRight" });
    expect(screen.getByTestId("dc-readout")).toHaveTextContent("2026-11-21");
    fireEvent.keyDown(svg, { key: "Escape" });
    expect(screen.queryByTestId("dc-readout")).toBeNull();
  });
});
