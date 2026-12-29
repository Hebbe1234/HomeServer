// Shared by this folder's tests: one section, one view, through the real host.
import { screen } from "@testing-library/react";

import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { fakeHub, renderWith, type Handler } from "../testHub";
import type { SectionMeta, View } from "../types";

export async function show(meta: SectionMeta, view: View, handlers: Record<string, Handler> = {}, always = false) {
  const fetched = fakeHub(handlers);
  const result = await renderWith(
    [meta],
    <PageData needsToday={false}>
      <SectionHost meta={meta} view={view} always={always} />
    </PageData>,
  );
  return { ...result, fetched };
}

/** The words of the section's lines, one per line element. */
export function lines(): string[] {
  return Array.from(document.querySelectorAll(".mini-line"), (e) => e.textContent ?? "");
}

export const openLink = () => screen.queryByRole("link", { name: /^Open / });
