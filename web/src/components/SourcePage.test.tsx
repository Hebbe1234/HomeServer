import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { NotFoundPage, SourcePage } from "./SourcePage";

const now = new Date("2026-11-25T12:14:00Z");
const updatedAt = "2026-11-25T12:00:00Z";

describe("SourcePage", () => {
  it("renders header, updated line and content", () => {
    render(
      <SourcePage label="Instapaper" updatedAt={updatedAt} now={now}>
        <p>content</p>
      </SourcePage>,
    );
    expect(screen.getByRole("heading", { name: "Instapaper" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "← Today" })).toHaveAttribute("href", "#/");
    expect(screen.getByText("Updated 14 min ago")).toBeInTheDocument();
    expect(screen.getByText("content")).toBeInTheDocument();
  });

  it("shows a stale banner above the content", () => {
    render(
      <SourcePage label="Films" updatedAt={updatedAt} now={now} stale>
        <p>content</p>
      </SourcePage>,
    );
    expect(screen.getByRole("status")).toHaveTextContent(/out of date/);
    expect(screen.getByText("content")).toBeInTheDocument();
  });

  it("shows the empty state instead of content", () => {
    render(
      <SourcePage label="Films" now={now} empty>
        <p>content</p>
      </SourcePage>,
    );
    expect(screen.getByText("Nothing here yet")).toBeInTheDocument();
    expect(screen.queryByText("content")).toBeNull();
  });

  it("shows the error state with the last data time", () => {
    render(
      <SourcePage label="Films" updatedAt={updatedAt} now={now} error>
        <p>content</p>
      </SourcePage>,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(/^Could not reach Films, showing the last data from /);
    expect(screen.queryByText("content")).toBeNull();
  });
});

describe("NotFoundPage", () => {
  it("is friendly and links back", () => {
    render(<NotFoundPage />);
    expect(screen.getByText("Page not found")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "← Today" })).toHaveAttribute("href", "#/");
  });
});
