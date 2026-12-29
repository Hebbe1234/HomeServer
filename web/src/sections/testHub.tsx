// Test support: a fake hub behind fetch, and small fake sections.
import { act, render } from "@testing-library/react";
import type { ReactElement } from "react";
import { vi } from "vitest";

import { LayoutProvider } from "../hooks/useLayout";
import type { LayoutDoc, Placement } from "./layout";
import { defineSection, type SectionMeta, type SectionModule } from "./types";

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status });
}

export function today(date = "2026-12-29") {
  return { date, in_window: true, items: [], tomorrow_preview: [], weather: null, sources: {} };
}

export type Handler = (url: string, init?: RequestInit) => Response | Promise<Response>;

/** Stubs fetch. Keys are "METHOD /path" or "/path" (GET); the query string is ignored. */
export function fakeHub(handlers: Record<string, Handler> = {}) {
  const all: Record<string, Handler> = {
    "/guest-mode": () => json({ active: false, reason: null, until: null }),
    "/ui/layout": () => json({ version: null, doc: null, can_undo: false }),
    "/today": () => json(today()),
    "POST /ui-events": () => json({}),
    ...handlers,
  };
  const fn = vi.fn(async (input: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const path = input.split("?")[0] ?? input;
    const handler = all[method === "GET" ? path : `${method} ${path}`];
    return handler ? handler(input, init) : json({ detail: "no such route" }, 404);
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

export function calls(fn: ReturnType<typeof fakeHub>, path: string): number {
  return fn.mock.calls.filter(([url]) => url.split("?")[0] === path).length;
}

export interface FakeState {
  data?: string | null;
  relevant?: boolean;
  urgent?: boolean;
}

/** A section showing "<id> mini|medium|full"; `load` is a spy. */
export function fake(
  id: string,
  { state = {}, ...meta }: Partial<SectionMeta> & { state?: FakeState } = {},
  module: Partial<SectionModule<string>> = {},
): SectionMeta {
  const built = defineSection<string>({
    use: () => ({ data: state.data === undefined ? id : state.data, relevant: state.relevant ?? true, urgent: state.urgent }),
    Mini: ({ data }) => <p>{data} mini</p>,
    Medium: ({ data }) => <p>{data} medium</p>,
    Full: ({ data }) => <p>{data} full</p>,
    ...module,
  });
  return {
    id,
    label: `Label ${id}`,
    description: "",
    private: false,
    area: "home",
    load: vi.fn(async () => ({ default: built })),
    ...meta,
  };
}

export function place(section: string, extra: Partial<Placement> = {}): Placement {
  return { section, always: false, placed: false, ...extra };
}

export function docOf(areas: LayoutDoc["areas"], known: string[] = []): LayoutDoc {
  return { pages: [{ id: "home", label: "Today & home", button: true, custom: false }], areas, known };
}

export function hubDoc(doc: LayoutDoc, version = 1, canUndo = false): Handler {
  return () => json({ version, doc, can_undo: canUndo });
}

/** Lets answered requests and loaded modules reach the screen. */
export async function settle() {
  for (let i = 0; i < 3; i++) {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
  }
}

export async function renderWith(catalog: SectionMeta[], ui: ReactElement) {
  const result = render(<LayoutProvider catalog={catalog}>{ui}</LayoutProvider>);
  await settle();
  return result;
}
