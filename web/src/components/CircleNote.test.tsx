import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchCircleLine } from "../api/circle";
import { CircleNote } from "./CircleNote";

const SUNDAY = new Date(2026, 11, 13, 12, 0);
const MONDAY = new Date(2026, 11, 14, 12, 0);
const LINE = "Mette: 9 weeks, you usually meet every 5. You are free Thursday evening and Saturday lunch";

afterEach(() => vi.unstubAllGlobals());

describe("CircleNote", () => {
  it("shows the line on Sundays", () => {
    render(<CircleNote line={LINE} now={SUNDAY} />);
    expect(screen.getByText(LINE)).toBeInTheDocument();
  });

  it("is hidden on other days", () => {
    const { container } = render(<CircleNote line={LINE} now={MONDAY} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is hidden when nobody is overdue or nothing has loaded", () => {
    const { container } = render(<CircleNote line={null} now={SUNDAY} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("fetchCircleLine", () => {
  it("asks for slots and returns the first line", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ people: [{ line: LINE }, { line: "x" }] })));
    vi.stubGlobal("fetch", fetchMock);
    expect(await fetchCircleLine()).toBe(LINE);
    expect(fetchMock).toHaveBeenCalledWith("/circle?slots=true", expect.anything());
  });

  it("returns null for an empty list", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ people: [] }))));
    expect(await fetchCircleLine()).toBeNull();
  });

  it("rejects when the endpoint fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 500 })));
    await expect(fetchCircleLine()).rejects.toThrow(/HTTP 500/);
  });
});
