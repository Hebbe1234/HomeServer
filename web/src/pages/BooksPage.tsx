import { useEffect, useState } from "react";

import { fetchBooks, type Book, type Books } from "../api/books";
import { SourcePage } from "../components/SourcePage";
import { formatDate, formatDayMonth } from "../format";
import { stars } from "./FilmsPage";
import { registerSourcePage } from "./registry";

/** The same book can be stored twice under different edition ids; keep the first of each title+authors. */
function uniqueBooks(books: Book[]): Book[] {
  const seen = new Set<string>();
  return books.filter((b) => {
    const key = `${b.title.toLowerCase()}|${b.authors.join(",")}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function BookList({ id, heading, books }: { id: string; heading: string; books: Book[] }) {
  if (books.length === 0) return null;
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

export function BooksView({ books, now }: { books: Books; now: Date }) {
  const reading = uniqueBooks(books.currently_reading);
  const finished = uniqueBooks(books.recently_finished);
  return (
    <SourcePage label="Books" updatedAt={books.as_of} now={now} empty={reading.length + finished.length === 0}>
      <p className="lib-summary">
        {finished.length} book{finished.length === 1 ? "" : "s"} finished in the last year
        {books.average_rating != null ? `, average ${books.average_rating.toFixed(2)} of 5` : ""}
      </p>
      <BookList id="books-reading" heading="Currently reading" books={reading} />
      <BookList id="books-finished" heading="Finished" books={finished} />
    </SourcePage>
  );
}

export function BooksPage() {
  const [books, setBooks] = useState<Books | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const [now] = useState(() => new Date());

  useEffect(() => {
    const controller = new AbortController();
    fetchBooks(controller.signal).then(
      (data) => {
        setBooks(data);
        setLoaded(true);
        setFailed(false);
      },
      () => {
        if (!controller.signal.aborted) setFailed(true);
      },
    );
    return () => controller.abort();
  }, []);

  if (books && !failed) return <BooksView books={books} now={now} />;
  return (
    <SourcePage
      label="Books"
      now={now}
      error={failed}
      empty={loaded}
      emptyText="No books imported yet"
    />
  );
}

registerSourcePage({ id: "storygraph", label: "Books", Page: BooksPage });
