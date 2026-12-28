import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { InfoNote } from "./InfoNote";

describe("InfoNote", () => {
  it("keeps the text hidden until the ! button is tapped, and hides it again", () => {
    render(<InfoNote text="Data from TMDB." />);
    const button = screen.getByRole("button", { name: "About this data" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("Data from TMDB.")).not.toBeInTheDocument();
    fireEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Data from TMDB.")).toBeInTheDocument();
    fireEvent.click(button);
    expect(screen.queryByText("Data from TMDB.")).not.toBeInTheDocument();
  });
});
