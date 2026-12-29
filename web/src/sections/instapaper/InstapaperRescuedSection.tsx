import { useId } from "react";

import { formatAge } from "../../age";
import type { ReadingList } from "../../api/readingList";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { OfflineLinks } from "./OfflineLinks";
import { useReadingList } from "./useReadingList";

interface Data {
  list: ReadingList;
  now: Date;
}

function Full({ data: { list, now } }: ViewProps<Data>) {
  const heading = useId();
  return (
    <section className="ip-section" aria-labelledby={heading}>
      <h2 id={heading}>Rescued</h2>
      <p>Gone from Instapaper, but the saved copy is kept.</p>
      <ul className="ip-list">
        {list.rescued.map((item) => (
          <li key={item.id} className="ip-item">
            <h3 className="ip-item-title">{item.title}</h3>
            <p>
              {[item.domain, `saved ${formatAge(item.saved_at, now)} ago`].filter(Boolean).join(", ")}
              <OfflineLinks item={item} />
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Mini({ data: { list } }: ViewProps<Data>) {
  return (
    <section className="mini-section" aria-label="Rescued articles">
      <h2 className="mini-title">Rescued articles</h2>
      <p className="mini-line">{list.rescued.length} gone from Instapaper</p>
      <p className="mini-line">{list.rescued[0]?.title}</p>
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const list = useReadingList();
    return { data: list ? { list, now } : null, relevant: list !== null && list.rescued.length > 0 };
  },
  Mini,
  Medium: Full,
  Full,
});
