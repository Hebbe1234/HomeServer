import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PapercutButton } from "./PapercutButton";
import { resetCardEvents, useCardEvents } from "../hooks/useCardEvents";

function Tapper() {
  const { send } = useCardEvents("weather");
  return <button onClick={() => send("tapped")}>tap weather</button>;
}

function posts(fetchMock: ReturnType<typeof vi.fn>) {
  return fetchMock.mock.calls.filter(([url]) => url === "/papercuts");
}

beforeEach(() => {
  localStorage.clear();
  resetCardEvents();
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 201 })));
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  window.history.replaceState(null, "", "/");
});

describe("PapercutButton", () => {
  it("posts one papercut with the screen, device and note, then confirms", async () => {
    render(<PapercutButton screen="day" />);
    fireEvent.change(screen.getByLabelText("Papercut note"), { target: { value: " note covers task " } });
    fireEvent.click(screen.getByRole("button", { name: "Papercut" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Papercut logged");
    const [, init] = posts(vi.mocked(fetch) as never)[0]!;
    const body = JSON.parse((init as RequestInit).body as string);
    expect(body).toMatchObject({ text: "note covers task", screen: "day", device_kind: "laptop", events: [] });
    expect(screen.getByLabelText("Papercut note")).toHaveValue("");
  });

  it("attaches the card in focus and the last UI events", async () => {
    render(
      <>
        <Tapper />
        <PapercutButton screen="day" />
      </>,
    );
    fireEvent.click(screen.getByText("tap weather"));
    fireEvent.click(screen.getByRole("button", { name: "Papercut" }));
    await screen.findByRole("status");
    const [, init] = posts(vi.mocked(fetch) as never)[0]!;
    const body = JSON.parse((init as RequestInit).body as string);
    expect(body.card).toBe("weather");
    expect(body.events).toEqual([expect.objectContaining({ card: "weather", kind: "tap" })]);
  });

  it("debounces a double tap into one post", async () => {
    render(<PapercutButton screen="day" />);
    const button = screen.getByRole("button", { name: "Papercut" });
    fireEvent.click(button);
    fireEvent.click(button);
    await screen.findByRole("status");
    expect(posts(vi.mocked(fetch) as never)).toHaveLength(1);
  });

  it("is hidden on the kiosk", () => {
    window.history.replaceState(null, "", "/?device=kiosk");
    const { container } = render(<PapercutButton screen="day" />);
    expect(container).toBeEmptyDOMElement();
  });

  it("says so when the hub refuses", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 500 })));
    render(<PapercutButton screen="day" />);
    fireEvent.click(screen.getByRole("button", { name: "Papercut" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Could not log it");
  });
});
