// Shared by the Admin panel tests: one section through the real host, against a fake hub.
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { fakeHub, renderWith, type Handler } from "../testHub";
import type { SectionMeta, View } from "../types";
import { adminCatalog } from "./catalog";

export function panelMeta(id: string): SectionMeta {
  const meta = adminCatalog.find((m) => m.id === id);
  if (!meta) throw new Error(`no admin catalog entry ${id}`);
  return meta;
}

/** One copy of a panel in one view. */
export async function showPanel(id: string, view: View, handlers: Record<string, Handler> = {}) {
  const meta = panelMeta(id);
  const fetched = fakeHub(handlers);
  const result = await renderWith(
    [meta],
    <PageData needsToday={false}>
      <SectionHost meta={meta} view={view} always={false} />
    </PageData>,
  );
  return { ...result, fetched };
}

/** Two copies of one panel on a page: the medium and the full view. */
export async function showPanelPair(id: string, handlers: Record<string, Handler> = {}) {
  const meta = panelMeta(id);
  const fetched = fakeHub(handlers);
  const result = await renderWith(
    [meta],
    <PageData needsToday={false}>
      <SectionHost meta={meta} view="medium" always={false} />
      <SectionHost meta={meta} view="full" always={false} />
    </PageData>,
  );
  return { ...result, fetched };
}
