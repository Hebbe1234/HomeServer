import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Accessory, BoxPetData, PetMood } from "../api/boxPet";
import { useBoxPet } from "../hooks/useBoxPet";
import { BoxPetCard, BoxPetCompact } from "./BoxPet";

const pet = (mood: PetMood, over: Partial<BoxPetData> = {}): BoxPetData => ({
  mood,
  cause: mood === "happy" ? null : `${mood}: because`,
  meters: [
    { name: "fed", ok: mood !== "hungry", reason: mood === "hungry" ? "backup 3 days old" : null },
    { name: "rested", ok: true, reason: null },
    { name: "clean", ok: true, reason: null },
    { name: "well", ok: true, reason: null },
  ],
  as_of: "2026-12-11T10:00:00Z",
  streak: 0,
  longest_streak: 0,
  accessories: [],
  ...over,
});

afterEach(() => vi.unstubAllGlobals());

describe("BoxPetCompact", () => {
  it.each(["happy", "sleepy", "hungry", "dirty", "unwell", "unknown"] as PetMood[])(
    "draws the %s state",
    (mood) => {
      const { container } = render(<BoxPetCompact pet={pet(mood)} />);
      expect(container.querySelector(`svg[data-mood="${mood}"]`)).not.toBeNull();
      expect(screen.getByRole("img", { name: `The box is ${mood}` })).toBeInTheDocument();
    },
  );

  it("draws a distinct picture per mood", () => {
    const moods: PetMood[] = ["happy", "sleepy", "hungry", "dirty", "unwell", "unknown"];
    const markup = moods.map((m) => render(<BoxPetCompact pet={pet(m)} />).container.innerHTML);
    expect(new Set(markup).size).toBe(moods.length);
  });

  it("shows the cause line when not happy and none when happy", () => {
    const { rerender } = render(<BoxPetCompact pet={pet("hungry", { cause: "hungry: backup 3 days old" })} />);
    expect(screen.getByText("hungry: backup 3 days old")).toBeInTheDocument();
    rerender(<BoxPetCompact pet={pet("happy")} />);
    expect(document.querySelector(".boxpet-cause")).toBeNull();
  });

  it("shows the bandage only when unwell", () => {
    const { container, rerender } = render(<BoxPetCompact pet={pet("unwell")} />);
    expect(container.querySelector('[data-part="bandage"]')).not.toBeNull();
    rerender(<BoxPetCompact pet={pet("happy")} />);
    expect(container.querySelector('[data-part="bandage"]')).toBeNull();
  });

  it.each([
    [[], []],
    [["scarf"], ["scarf"]],
    [["scarf", "hat"], ["scarf", "hat"]],
    [["scarf", "hat", "glasses"], ["scarf", "hat", "glasses"]],
    [["scarf", "hat", "glasses", "crown"], ["scarf", "hat", "glasses", "crown"]],
  ] as [Accessory[], Accessory[]][])("draws accessories %j", (worn, expected) => {
    const { container } = render(<BoxPetCompact pet={pet("happy", { accessories: worn })} />);
    const drawn = [...container.querySelectorAll("[data-accessory]")].map((e) => e.getAttribute("data-accessory"));
    expect(drawn).toEqual(expected);
  });

  it("renders nothing without data", () => {
    const { container } = render(<BoxPetCompact pet={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("BoxPetCard", () => {
  it("shows meters with the reason and the streak", () => {
    render(<BoxPetCard pet={pet("hungry", { streak: 1, longest_streak: 9, accessories: ["scarf"] })} />);
    expect(screen.getByText("Fed: backup 3 days old")).toBeInTheDocument();
    expect(screen.getByText("Rested: ok")).toBeInTheDocument();
    expect(screen.getByText(/Streak: 1 day \(longest 9\), wearing scarf/)).toBeInTheDocument();
  });

  it("renders nothing without data", () => {
    const { container } = render(<BoxPetCard pet={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});

const BoxPetSlot = () => <BoxPetCompact pet={useBoxPet()} />;
const BoxPetHubCard = () => <BoxPetCard pet={useBoxPet()} />;

describe("loading and failure", () => {
  it("renders nothing while loading and when the fetch fails", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    const loading = render(<BoxPetSlot />);
    expect(loading.container).toBeEmptyDOMElement();
    loading.unmount();

    const fetchMock = vi.fn(async () => new Response("nope", { status: 500 }));
    vi.stubGlobal("fetch", fetchMock);
    const failed = render(<BoxPetHubCard />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/pet", expect.anything()));
    expect(failed.container).toBeEmptyDOMElement();
  });

  it("shows the pet once the hub answers", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(pet("sleepy")))));
    render(<BoxPetSlot />);
    expect(await screen.findByRole("img", { name: "The box is sleepy" })).toBeInTheDocument();
  });

  it("ignores an answer that is not a pet", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ mood: "angry" })));
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<BoxPetSlot />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
