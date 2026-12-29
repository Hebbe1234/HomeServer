import { Fragment } from "react";

import { emptyForGuest, useLayoutContext } from "../../hooks/useLayout";
import { useSectionGuest } from "../PageData";
import { canHaveButton, pageHref } from "../pages";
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
    const links = doc.pages.filter(
      (p) => p.button && canHaveButton(p.id) && !(guestOn && emptyForGuest(doc, catalog, p)),
    );
    return { data: links, relevant: links.length > 0 };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
