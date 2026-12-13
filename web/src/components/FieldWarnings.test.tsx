import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import FieldWarnings from "./FieldWarnings";

afterEach(() => vi.unstubAllGlobals());

function stub(body: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body))),
  );
}

const HEALTHY = {
  source: "weather",
  last_success: null,
  last_error: null,
  last_attempt: null,
  stale: false,
};

describe("FieldWarnings", () => {
  it("lists each warning with its text", async () => {
    const text = "garmin: resting_hr empty for 3 days, was 97% filled";
    stub([
      HEALTHY,
      {
        ...HEALTHY,
        source: "garmin",
        field_warnings: [
          { field: "resting_hr", days: 3, baseline: 0.97, text },
        ],
      },
    ]);
    render(<FieldWarnings />);
    expect(
      await screen.findByRole("heading", { name: "Quiet failures" }),
    ).toBeInTheDocument();
    expect(screen.getByText(text)).toBeInTheDocument();
    expect(screen.getByText("1 quiet failure")).toBeInTheDocument();
    expect(screen.getByLabelText("needs attention")).toBeInTheDocument();
  });

  it("renders nothing when no source has warnings", async () => {
    stub([HEALTHY]);
    const { container } = render(<FieldWarnings />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing when the request fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("no", { status: 500 })),
    );
    const { container } = render(<FieldWarnings />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
