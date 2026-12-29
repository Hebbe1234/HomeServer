import type { ReactNode } from "react";

import { BackLink, NotFoundPage } from "../components/SourcePage";
import { emptyForGuest, useLayoutContext, useNeedsToday } from "../hooks/useLayout";
import { useAdminToken } from "./adminToken";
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

interface PageProps {
  id: string;
  notice?: ReactNode;
  title?: string;
  /** Drawn in the header after the title. It cannot be moved. */
  extra?: ReactNode;
  /** Drawn in place of the sections while there is no admin token. */
  locked?: ReactNode;
  /** Extra classes on the page, and on a box around the sections, for a page with a look of its own. */
  className?: string;
  bodyClassName?: string;
  /** Drawn under the sections. It cannot be moved. */
  footer?: ReactNode;
}

/** A page that is nothing but its arrangement: title, back link and sections. */
export function LayoutPage({ id, ...look }: PageProps) {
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
      <Arranged page={page} {...look} />
    </PageData>
  );
}

/** Its title says what is on it, so a guest is not shown that of a page with nothing for them. */
function Arranged({
  page,
  notice,
  title,
  extra,
  locked,
  className,
  bodyClassName,
  footer,
}: Omit<PageProps, "id"> & { page: PageEntry }) {
  const { doc, catalog } = useLayoutContext();
  const { known, guestOn } = useSectionGuest();
  const { token } = useAdminToken();
  if (guestOn && emptyForGuest(doc, catalog, page)) {
    if (known) return <NotFoundPage />;
    return (
      <div className="source-page">
        <header className="source-head">
          <BackLink />
        </header>
        <p className="empty">Loading…</p>
      </div>
    );
  }
  const sections = locked && token === null ? locked : <Area area={page.id} foldable />;
  return (
    <div className={className ? `source-page ${className}` : "source-page"}>
      <header className="source-head">
        <BackLink />
        <h1 className="source-title">{title ?? page.label}</h1>
        {extra}
      </header>
      {notice}
      {bodyClassName ? <div className={bodyClassName}>{sections}</div> : sections}
      {footer}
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
