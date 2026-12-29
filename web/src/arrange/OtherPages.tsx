import type { LayoutDoc } from "../sections/layout";
import { pageHref } from "../sections/pages";
import { pageColumns } from "./model";
import { ButtonTools, type PageActions } from "./PageTools";

/** Pages whose sections cannot be arranged yet; only their home button can be changed. */
export function OtherPages({ doc, actions }: { doc: LayoutDoc; actions: PageActions }) {
  const movable = pageColumns(doc);
  const others = doc.pages.filter((page) => !movable.includes(page));
  if (others.length === 0) return null;
  return (
    <section className="arr-other" aria-label="Not movable yet">
      <h2 className="arr-title">Not movable yet</h2>
      <p className="arr-note">These pages cannot be arranged yet. You can still choose their buttons on the home page.</p>
      <ul className="arr-other-list">
        {others.map((page) => (
          <li key={page.id}>
            <a className="arr-other-name" href={pageHref(page.id)}>
              {page.label}
            </a>
            <ButtonTools doc={doc} page={page} named order={page.button} actions={actions} />
          </li>
        ))}
      </ul>
    </section>
  );
}
