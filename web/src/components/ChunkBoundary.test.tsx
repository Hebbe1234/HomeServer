import { render, screen } from "@testing-library/react";
import { lazy, Suspense } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ChunkBoundary } from "./ChunkBoundary";

afterEach(() => vi.restoreAllMocks());

describe("ChunkBoundary", () => {
  it("shows a retry message when the chunk fails to load", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const Broken = lazy(() => Promise.reject(new Error("chunk failed")));
    render(
      <ChunkBoundary>
        <Suspense fallback={null}>
          <Broken />
        </Suspense>
      </ChunkBoundary>,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(/could not load/i);
    expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
  });
});
