import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Today } from "../api/today";
import { SourceNotes } from "./SourceNotes";

const NOW = new Date("2026-11-23T18:00:00Z");
type Sources = Today["sources"];

function sources(extra: Partial<Sources> = {}): Sources {
  return {
    weather: { available: true, as_of: "2026-11-23T17:50:00Z", stale: false },
    todoist: { available: true, as_of: "2026-11-23T17:50:00Z", stale: false },
    gcal: { available: true, as_of: "2026-11-23T17:50:00Z", stale: false },
    ...extra,
  };
}

describe("SourceNotes", () => {
  it("is silent when every source is fresh", () => {
    const { container } = render(<SourceNotes sources={sources()} now={NOW} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("says a source has no data yet", () => {
    render(
      <SourceNotes
        sources={sources({
          gcal: { available: false, as_of: null, stale: false },
          todoist: { available: false, as_of: null, stale: false },
        })}
        now={NOW}
      />,
    );
    expect(screen.getByText("Calendar: no data yet")).toBeInTheDocument();
    expect(screen.getByText("Tasks: no data yet")).toBeInTheDocument();
  });

  it("says how old stale data is", () => {
    render(
      <SourceNotes
        sources={sources({
          gcal: { available: true, as_of: "2026-11-23T15:10:00Z", stale: true },
          todoist: { available: true, as_of: "2026-11-23T17:00:00Z", stale: true },
        })}
        now={NOW}
      />,
    );
    expect(screen.getByText("Calendar: 2 h old")).toBeInTheDocument();
    expect(screen.getByText("Tasks: 1 h old")).toBeInTheDocument();
  });

  it("leaves the weather to its own note", () => {
    const { container } = render(
      <SourceNotes
        sources={sources({ weather: { available: false, as_of: null, stale: true } })}
        now={NOW}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("says nothing about a muted source", () => {
    const { container } = render(
      <SourceNotes
        sources={sources({
          gcal: { available: true, as_of: "2026-11-20T10:00:00Z", stale: true, muted: true },
          todoist: { available: false, as_of: null, stale: false, muted: true },
        })}
        now={NOW}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
