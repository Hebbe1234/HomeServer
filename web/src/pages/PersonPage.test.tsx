import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { personCatalog } from "../sections/person/catalog";
import { fakeHub, json, renderWith, settle } from "../sections/testHub";
import PersonPage from "./PersonPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("PersonPage", () => {
  it("is titled with the person and draws their sections", async () => {
    fakeHub({
      "/people": () => json({ name: "Mette Hansen", aliases: ["Mette"], person_id: 3, birthday_id: null, gift_ideas: ["Tea pot"] }),
    });
    await renderWith(personCatalog, <PersonPage name="Mette Hansen" />);
    expect(await screen.findByRole("heading", { level: 1, name: "Mette Hansen" })).toBeInTheDocument();
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getByText("Tea pot")).toBeInTheDocument();
    expect(screen.getByText("Also: Mette")).toBeInTheDocument();
  });

  it("keeps the name as title when the hub does not know the person", async () => {
    fakeHub({ "/people": () => json({ detail: "no such person" }, 404) });
    await renderWith(personCatalog, <PersonPage name="Ghost" />);
    expect(await screen.findByText("The hub does not know this person.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Ghost" })).toBeInTheDocument();
  });
});
