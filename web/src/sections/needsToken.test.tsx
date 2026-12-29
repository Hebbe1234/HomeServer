import { act, cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { setAdminToken } from "../api/admin";
import { resetAdminToken, useAdminToken } from "./adminToken";
import { PageData, PreviewContext, usePageArea } from "./PageData";
import { Area } from "./Area";
import { LayoutPage, SingleSection } from "./LayoutPage";
import { SectionHost } from "./SectionHost";
import { docOf, fake, fakeHub, hubDoc, json, place, renderWith, settle } from "./testHub";

afterEach(() => {
  cleanup();
  localStorage.clear();
  resetAdminToken();
  vi.unstubAllGlobals();
});

const guestOn = () => json({ active: true, reason: "manual", until: null });
const useWhere = () => ({ data: String(usePageArea()), relevant: true });

function Rejecting({ data }: { data: string }) {
  const { reject } = useAdminToken();
  return (
    <p>
      {data} open <button onClick={() => reject()}>reject {data}</button>
    </p>
  );
}
const locked = (id: string) => fake(id, { needsToken: true, private: true }, { Full: Rejecting });

const both = (a = locked("a"), b = locked("b")) => (
  <PageData needsToday={false}>
    <SectionHost meta={a} view="full" always={false} />
    <SectionHost meta={b} view="full" always={false} />
  </PageData>
);

describe("needsToken", () => {
  it("shows a way to Admin and runs nothing without a token", async () => {
    fakeHub();
    const use = vi.fn(() => ({ data: "x", relevant: true }));
    const meta = fake("a", { needsToken: true, private: true }, { use });
    await renderWith([meta], both(meta, fake("b")));
    expect(screen.getByRole("heading", { name: "Label a" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Unlock in Admin" })).toHaveAttribute("href", "#/admin");
    expect(meta.load).not.toHaveBeenCalled();
    expect(use).not.toHaveBeenCalled();
  });

  it("saving a token unlocks every section", async () => {
    fakeHub();
    const [a, b] = [locked("a"), locked("b")];
    await renderWith([a, b], both(a, b));
    expect(screen.getAllByRole("link", { name: "Unlock in Admin" })).toHaveLength(2);
    await act(async () => setAdminToken("tok"));
    await settle();
    expect(screen.getByText(/a open/)).toBeInTheDocument();
    expect(screen.getByText(/b open/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Unlock in Admin" })).toBeNull();
  });

  it("a rejected token locks every section once", async () => {
    setAdminToken("bad");
    fakeHub();
    const [a, b] = [locked("a"), locked("b")];
    await renderWith([a, b], both(a, b));
    await settle();
    const [first, second] = screen.getAllByRole("button", { name: /^reject/ });
    await act(async () => {
      first?.click();
      second?.click();
    });
    expect(screen.getAllByRole("link", { name: "Unlock in Admin" })).toHaveLength(2);
    expect(screen.queryByText(/a open/)).toBeNull();
  });

  it("shows a guest nothing of a private one", async () => {
    fakeHub({ "/guest-mode": guestOn });
    const [a, b] = [locked("a"), locked("b")];
    const { container } = await renderWith([a, b], both(a, b));
    expect(container.textContent).toBe("");
  });
});

describe("usePageArea", () => {
  const where = () => fake("a", {}, { use: useWhere });

  it("is the area the section is drawn in", async () => {
    fakeHub();
    await renderWith([where()], <PageData needsToday={false}><Area area="home" /></PageData>);
    expect(screen.getByText("home full")).toBeInTheDocument();
  });

  it("usePageArea is null on #/x", async () => {
    fakeHub();
    await renderWith([where()], <SingleSection id="a" />);
    expect(screen.getByText("null full")).toBeInTheDocument();
  });

  it("is null in a preview", async () => {
    fakeHub();
    await renderWith(
      [where()],
      <PreviewContext.Provider value>
        <PageData needsToday={false}>
          <Area area="home" />
        </PageData>
      </PreviewContext.Provider>,
    );
    expect(screen.getByText("null full")).toBeInTheDocument();
  });
});

describe("LayoutPage extra, locked and waiting", () => {
  it("draws extra after the title", async () => {
    fakeHub();
    await renderWith([fake("a")], <LayoutPage id="home" extra={<a href="#/x">More</a>} />);
    const title = screen.getByRole("heading", { name: "Today & home" });
    expect(title.nextElementSibling).toBe(screen.getByRole("link", { name: "More" }));
  });

  it("draws locked in place of the sections while there is no token", async () => {
    fakeHub();
    const meta = fake("a");
    await renderWith([meta], <LayoutPage id="home" locked={<p>Token please</p>} />);
    expect(screen.getByText("Token please")).toBeInTheDocument();
    expect(meta.load).not.toHaveBeenCalled();
    await act(async () => setAdminToken("tok"));
    await settle();
    expect(screen.queryByText("Token please")).toBeNull();
    expect(screen.getByText("a full")).toBeInTheDocument();
  });

  it("shows the back link while an all-private page waits for guest status", async () => {
    const doc = docOf({ "c-mine": [place("a", { placed: true })] }, ["a"]);
    doc.pages.push({ id: "c-mine", label: "Gift ideas", button: true, custom: true });
    fakeHub({ "/ui/layout": hubDoc(doc), "/guest-mode": () => new Promise<Response>(() => {}) });
    await renderWith([fake("a", { private: true, area: null })], <LayoutPage id="c-mine" />);
    expect(screen.getByRole("link", { name: /Today$/ })).toHaveAttribute("href", "#/");
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    expect(screen.queryByText("Gift ideas")).toBeNull();
  });
});
