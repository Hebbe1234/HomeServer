import { useId } from "react";

import type { Book, Books } from "../../api/books";
import { formatAge } from "../../age";
import { formatDate, formatDayMonth, stars } from "../../format";

export function BookList({ heading, books }: { heading: string; books: Book[] }) {
  const id = useId();
  return (
    <section className="lib-section" aria-labelledby={id}>
      <h2 id={id}>{heading}</h2>
      <ul className="lib-list">
        {books.map((b) => (
          <li key={`${b.title}|${b.authors.join(",")}`} className="lib-item">
            <h3 className="lib-item-title">{b.title}</h3>
            {b.authors.length > 0 && <p>{b.authors.join(", ")}</p>}
            {(b.finished || b.rating != null) && (
              <p>
                {b.rating != null && <span className="lib-accent">{stars(b.rating)}</span>}
                {b.rating != null && b.finished && " · "}
                {b.finished && (
                  <>
                    {formatDate(b.finished).weekdayShort} {formatDayMonth(b.finished)}
                  </>
                )}
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function finishedSummary(books: Books, finished: number): string {
  return `${finished} book${finished === 1 ? "" : "s"} finished in the last year${
    books.average_rating != null ? `, average ${books.average_rating.toFixed(2)} of 5` : ""
  }`;
}

/** What the Books page said above its lists: the summary and when it was read. */
export function BooksHeader({ books, finished, now }: { books: Books; finished: number; now: Date }) {
  return (
    <>
      <p className="lib-summary">{finishedSummary(books, finished)}</p>
      <p className="source-updated">Updated {formatAge(books.as_of, now)} ago</p>
    </>
  );
}
