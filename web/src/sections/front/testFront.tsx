// Test support for the front sections: one section (or two) on a page, against a fake hub.
import { screen } from "@testing-library/react";
import { beforeAll } from "vitest";

import { SectionHost } from "../SectionHost";
import { PageData } from "../PageData";
import { json, renderWith, type Handler } from "../testHub";
import type { SectionMeta, View } from "../types";
import { frontCatalog } from "./catalog";

export function meta(id: string): SectionMeta {
  const found = frontCatalog.find((m) => m.id === id);
  if (!found) throw new Error(`no section ${id}`);
  return found;
}

/** Loads the chunks once, so that a test never waits for a module transform. */
export function preload() {
  beforeAll(async () => {
    await Promise.all(frontCatalog.map((m) => m.load()));
  }, 30_000);
}

export function body(data: unknown, status = 200): Handler {
  return () => json(data, status);
}

export async function show(id: string, view: View, always = false) {
  return renderWith(
    frontCatalog,
    <PageData needsToday>
      <SectionHost meta={meta(id)} view={view} always={always} />
    </PageData>,
  );
}

export const quiet = () => screen.queryByText("Nothing right now") ?? screen.queryByText("No data yet");
