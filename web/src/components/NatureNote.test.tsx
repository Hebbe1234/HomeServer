import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Nature } from "../api/nature";
import { NatureNote } from "./NatureNote";

const NOTE = "First Grus grus of the season: 4 logged, nearest 6 km away, you are free this evening";
const base: Nature = {
  status: "ok",
  as_of: "2026-12-01T06:00:00Z",
  notable: "First Grus grus of the season: 4 logged, nearest 6 km away",
  top_species: [{ species: "Grus grus", count: 4, nearest_km: 6 }],
  note: NOTE,
};

describe("NatureNote", () => {
  it("shows the single note line", () => {
    render(<NatureNote nature={base} />);
    expect(screen.getByText(NOTE)).toBeInTheDocument();
  });

  it("links species to the local article only when present", () => {
    const withUrl: Nature = {
      ...base,
      top_species: [{ species: "Grus grus", count: 4, nearest_km: 6, ark_url: "http://kiwix/c/Grus_grus" }],
    };
    render(<NatureNote nature={withUrl} />);
    expect(screen.getByRole("link", { name: "Read locally" }).getAttribute("href")).toBe("http://kiwix/c/Grus_grus");
  });

  it("names the species in Danish rather than Latin when the hub knows the name", () => {
    const danish: Nature = {
      ...base,
      top_species: [
        { species: "Grus grus", name_da: "Trane", count: 4, nearest_km: 6, ark_url: "http://kiwix/c/Grus_grus" },
      ],
    };
    render(<NatureNote nature={danish} />);
    expect(screen.getByText(/Trane/)).toBeInTheDocument();
    expect(screen.queryByText(/Grus grus (?!of)/)).toBeNull();
  });

  it("shows no link when Ark is off", () => {
    render(<NatureNote nature={base} />);
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("is absent when nothing is notable", () => {
    const { container } = render(<NatureNote nature={{ ...base, notable: null, note: null }} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is absent when the source is stale", () => {
    const { container } = render(
      <NatureNote nature={{ ...base, status: "stale", notable: null, note: null, top_species: [] }} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("is absent without an answer", () => {
    const { container } = render(<NatureNote nature={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
