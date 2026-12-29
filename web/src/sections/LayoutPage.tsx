import type { ReactNode } from "react";

import { BackLink, NotFoundPage } from "../components/SourcePage";
import { emptyForGuest, useLayoutContext, useNeedsToday } from "../hooks/useLayout";
import { Area } from "./Area";
import type { PageEntry } from "./layout";
import { PageData, useSectionGuest } from "./PageData";
import { SectionHost } from "./SectionHost";

/** Whether there is such a page cannot be told yet; the next poll asks again. */
function Unreached() {
  return (
    <div className="source-page">
      <header className="source-head">
        <BackLink />
      </header>
      <p className="source-error" role="alert">
        Could not reach the hub
      </p>
    </div>
  );
}

/** A page that is nothing but its arrangement: title, back link and sections. */
export function LayoutPage({ id, notice, title }: { id: string; notice?: ReactNode; title?: string }) {
  const { doc, settled, source } = useLayoutContext();
  const needsToday = useNeedsToday([id]);
  const page = doc.pages.find((p) => p.id === id);
  if (!page) {
    // A page made on another device is unknown until the hub has answered.
    if (!settled) return <p className="empty">Loading…</p>;
    return source === "hub" ? <NotFoundPage /> : <Unreached />;
  }
  return (
    <PageData key={id} needsToday={needsToday}>
      <Arranged page={page} notice={notice} title={title} />
    </PageData>
  );
}

/** Its title says what is on it, so a guest is not shown that of a page with nothing for them. */
function Arranged({ page, notice, title }: { page: PageEntry; notice: ReactNode; title?: string }) {
  const { doc, catalog } = useLayoutContext();
  const { known, guestOn } = useSectionGuest();
  if (guestOn && emptyForGuest(doc, catalog, page)) {
    return known ? <NotFoundPage /> : <p className="empty">Loading…</p>;
  }
  return (
    <div className="source-page">
      <header className="source-head">
        <BackLink />
        <h1 className="source-title">{title ?? page.label}</h1>
      </header>
      {notice}
      <Area area={page.id} foldable />
    </div>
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
