import { BackLink, NotFoundPage } from "../components/SourcePage";
import { useLayoutContext, useNeedsToday } from "../hooks/useLayout";
import { Area } from "./Area";
import { PageData } from "./PageData";
import { SectionHost } from "./SectionHost";

/** A page that is nothing but its arrangement: title, back link and sections. */
export function LayoutPage({ id }: { id: string }) {
  const { doc, settled } = useLayoutContext();
  const needsToday = useNeedsToday([id]);
  const page = doc.pages.find((p) => p.id === id);
  if (!page) {
    // A page made on another device is unknown until the hub has answered.
    return settled ? <NotFoundPage /> : <p className="empty">Loading…</p>;
  }
  return (
    <PageData key={id} needsToday={needsToday}>
      <div className="source-page">
        <header className="source-head">
          <BackLink />
          <h1 className="source-title">{page.label}</h1>
        </header>
        <Area area={id} foldable />
      </div>
    </PageData>
  );
}

/** `#/x/<id>`: one section in full. No title of its own, so nothing of a private one shows to a guest. */
export function SingleSection({ id }: { id: string }) {
  const meta = useLayoutContext().catalog.find((m) => m.id === id);
  if (!meta) return <NotFoundPage />;
  return (
    <PageData key={id} needsToday={meta.today === true}>
      <div className="source-page">
        <header className="source-head">
          <BackLink />
        </header>
        <SectionHost meta={meta} view="full" always />
      </div>
    </PageData>
  );
}
