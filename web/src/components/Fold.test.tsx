import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { FoldsStartOpen } from "../sections/foldsStartOpen";
import { Fold } from "./Fold";

describe("Fold", () => {
  it("shows the title and the status in the closed heading", () => {
    render(
      <Fold title="Field warnings" status="3 need a look">
        <p>inside</p>
      </Fold>,
    );
    expect(screen.getByText("Field warnings")).toBeInTheDocument();
    expect(screen.getByText("3 need a look")).toBeInTheDocument();
  });

  it("marks a heading that needs attention", () => {
    render(
      <Fold title="Field warnings" attention>
        <p>inside</p>
      </Fold>,
    );
    expect(screen.getByLabelText("needs attention")).toBeInTheDocument();
  });

  it("shows no mark when nothing needs attention", () => {
    render(
      <Fold title="Dead series">
        <p>inside</p>
      </Fold>,
    );
    expect(screen.queryByLabelText("needs attention")).toBeNull();
  });

  it("keeps the children mounted while closed", () => {
    render(
      <Fold title="Taste">
        <p>inside</p>
      </Fold>,
    );
    expect(screen.getByText("inside")).toBeInTheDocument();
    expect(screen.getByRole("group")).not.toHaveAttribute("open");
  });

  it("opens when the heading is clicked", async () => {
    render(
      <Fold title="Taste">
        <p>inside</p>
      </Fold>,
    );
    await userEvent.click(screen.getByText("Taste"));
    expect(screen.getByRole("group")).toHaveAttribute("open");
  });

  it("starts open where a section has the page to itself, but its inner folds do not", () => {
    render(
      <FoldsStartOpen.Provider value={true}>
        <Fold title="Taste">
          <Fold title="Inner">
            <p>inside</p>
          </Fold>
        </Fold>
      </FoldsStartOpen.Provider>,
    );
    const [outer, inner] = screen.getAllByRole("group");
    expect(outer).toHaveAttribute("open");
    expect(inner).not.toHaveAttribute("open");
  });

  it("can start open", () => {
    render(
      <Fold title="Taste" defaultOpen>
        <p>inside</p>
      </Fold>,
    );
    expect(screen.getByRole("group")).toHaveAttribute("open");
  });
});
