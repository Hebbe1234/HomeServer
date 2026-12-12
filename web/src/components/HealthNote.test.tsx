import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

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
    render(
      <HealthNote health={{ status: "critical", problems: [...problems] }} />,
    );
    const note = screen.getByRole("alert");
    expect(note).toHaveTextContent("Critical");
    expect(note).toHaveTextContent("Disk / 96% full");
    expect(note).toHaveTextContent("Backup 40 h old");
    expect(note).toHaveClass("health-critical");
  });

  describe("runway", () => {
    const item = (name: string, days: number, urgent = true) => ({
      name,
      days_left: days,
      renew_hint: `renew ${name}`,
      reason: null,
      urgent,
    });

    it("shows the most urgent items even when the server is ok", () => {
      const health: ServerHealth = {
        status: "ok",
        problems: [],
        runway: [
          item("google", 2.4),
          item("garmin", 5),
          item("certificate", 9),
        ],
      };
      render(<HealthNote health={health} />);
      const note = screen.getByRole("status");
      expect(note).toHaveTextContent("google: 2.4 days left");
      expect(note).toHaveTextContent("renew google");
      expect(note).toHaveTextContent("garmin: 5 days left");
      expect(note).toHaveTextContent("certificate: 9 days left");
    });

    it("shows at most three and skips items that are not urgent or unknown", () => {
      const health: ServerHealth = {
        status: "ok",
        problems: [],
        runway: [
          item("a", 1),
          item("b", 2),
          item("c", 3),
          item("d", 4),
          item("e", 90, false),
          { ...item("f", 0), days_left: null, urgent: false },
        ],
      };
      render(<HealthNote health={health} />);
      const note = screen.getByRole("status");
      expect(note).toHaveTextContent("c: 3 days left");
      expect(note).not.toHaveTextContent("d: 4 days left");
      expect(note).not.toHaveTextContent("e:");
    });

    it("says 1 day and 0 days correctly", () => {
      render(
        <HealthNote
          health={{
            status: "ok",
            problems: [],
            runway: [item("x", 1), item("y", 0)],
          }}
        />,
      );
      expect(screen.getByText(/x: 1 day left/)).toBeInTheDocument();
      expect(screen.getByText(/y: expires today/)).toBeInTheDocument();
    });

    it("is hidden when nothing is urgent", () => {
      const health: ServerHealth = {
        status: "ok",
        problems: [],
        runway: [item("google", 30, false)],
      };
      const { container } = render(<HealthNote health={health} />);
      expect(container).toBeEmptyDOMElement();
    });

    it("sits under the problems of a warning", () => {
      render(
        <HealthNote
          health={{
            status: "warn",
            problems: [problems[1]],
            runway: [item("google", 2)],
          }}
        />,
      );
      expect(screen.getByRole("status")).toHaveTextContent("Backup 40 h old");
      expect(screen.getByRole("status")).toHaveTextContent(
        "google: 2 days left",
      );
    });
  });

  describe("dismissing", () => {
    beforeEach(() => localStorage.clear());

    const warn: ServerHealth = {
      status: "warn",
      problems: [problems[1]],
      runway: [
        { name: "google", days_left: 2, renew_hint: "renew", reason: null, urgent: true },
      ],
    };

    it("hides a dismissed runway item and remembers it", () => {
      const { unmount } = render(<HealthNote health={warn} />);
      fireEvent.click(screen.getByRole("button", { name: "Dismiss google" }));
      expect(screen.queryByText(/google:/)).not.toBeInTheDocument();
      expect(screen.getByText("Server: Backup 40 h old")).toBeInTheDocument();
      unmount();
      render(<HealthNote health={warn} />);
      expect(screen.queryByText(/google:/)).not.toBeInTheDocument();
    });

    it("removes the whole note once everything is dismissed", () => {
      const { container } = render(<HealthNote health={warn} />);
      fireEvent.click(screen.getByRole("button", { name: "Dismiss google" }));
      fireEvent.click(screen.getByRole("button", { name: "Dismiss Backup 40 h old" }));
      expect(container).toBeEmptyDOMElement();
    });

    it("lets a warning come back the next day", () => {
      localStorage.setItem("health-dismissed:runway:google", "2020-01-01");
      render(<HealthNote health={warn} />);
      expect(screen.getByText(/google:/)).toBeInTheDocument();
    });

    it("never offers to dismiss a critical problem", () => {
      render(<HealthNote health={{ status: "critical", problems: [problems[0]] }} />);
      expect(screen.getByText("Server: Disk / 96% full")).toBeInTheDocument();
      expect(screen.queryByRole("button")).not.toBeInTheDocument();
    });
  });
});
