import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ServerHealth } from "../api/serverHealth";
import { HealthNote } from "./HealthNote";

const problems = [
  { check: "disk:/", level: "critical", message: "Disk / 96% full" },
  { check: "backup", level: "warn", message: "Backup 40 h old" },
] as const;

describe("HealthNote", () => {
  it("renders nothing when ok", () => {
    const health: ServerHealth = { status: "ok", problems: [] };
    const { container } = render(<HealthNote health={health} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing without a verdict (request failed)", () => {
    const { container } = render(<HealthNote health={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("lists the problems on a warning", () => {
    render(<HealthNote health={{ status: "warn", problems: [problems[1]] }} />);
    expect(screen.getByText("Server: Backup 40 h old")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Warning");
  });

  it("marks critical in words, not only colour", () => {
    render(<HealthNote health={{ status: "critical", problems: [...problems] }} />);
    const note = screen.getByRole("alert");
    expect(note).toHaveTextContent("Critical");
    expect(note).toHaveTextContent("Disk / 96% full");
    expect(note).toHaveTextContent("Backup 40 h old");
    expect(note).toHaveClass("health-critical");
  });
});
