import { Fragment } from "react";

import { useLayoutContext, placementsIn } from "../../hooks/useLayout";
import { useSectionGuest } from "../PageData";
import { BUILTIN_PAGES, pageHref } from "../pages";
import { defineSection, type ViewProps } from "../types";

interface PageLink {
  id: string;
  label: string;
}

function Links({ data }: { data: PageLink[] }) {
  return (
    <ul className="topic-links-list">
      {data.map((page) => (
        <li key={page.id}>
          <a className="topic-link" href={pageHref(page.id)}>
            {page.label}
          </a>
        </li>
      ))}
    </ul>
  );
}

function Mini({ data }: ViewProps<PageLink[]>) {
  return (
    <nav className="mini-section" aria-label="Topics">
      <h2 className="mini-title">Pages</h2>
      <p className="mini-line">
        {data.map((page, index) => (
          <Fragment key={page.id}>
            {index > 0 && " · "}
            <a href={pageHref(page.id)}>{page.label}</a>
          </Fragment>
        ))}
      </p>
    </nav>
  );
}

function Card({ data }: ViewProps<PageLink[]>) {
  return (
    <nav className="topic-links" aria-label="Topics">
      <Links data={data} />
    </nav>
  );
}

export default defineSection<PageLink[]>({
  use: () => {
    const { doc, catalog } = useLayoutContext();
    const { guestOn } = useSectionGuest();
    const privateById = new Map(catalog.map((m) => [m.id, m.private]));
    /** A page a guest would find empty: it has sections, and every one is private. */
    const allPrivate = (id: string, custom: boolean) => {
      if (!custom && !BUILTIN_PAGES.find((p) => p.id === id)?.movable) return false;
      const placed = placementsIn(doc, id).filter((p) => privateById.has(p.section));
      return placed.length > 0 && placed.every((p) => privateById.get(p.section));
    };
    const links = doc.pages.filter((p) => p.button && !(guestOn && allPrivate(p.id, p.custom)));
    return { data: links, relevant: links.length > 0 };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
