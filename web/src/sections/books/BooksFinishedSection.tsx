import type { Book, Books } from "../../api/books";
import { usePolled } from "../../hooks/usePolled";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { BookList, BooksHeader, finishedSummary } from "./BookList";
import { BOOKS_POLL_MS, booksRequest, uniqueBooks } from "./useBooksPage";

interface Data {
  books: Books;
  finished: Book[];
  readingCount: number;
  now: Date;
}

function Full({ data: { books, finished, readingCount, now } }: ViewProps<Data>) {
  return (
    <>
      {/* With no reading section to carry it, the summary stays with the finished list. */}
      {readingCount === 0 && <BooksHeader books={books} finished={finished.length} now={now} />}
      <BookList heading="Finished" books={finished} />
    </>
  );
}

function Mini({ data: { books, finished } }: ViewProps<Data>) {
  return (
    <section className="mini-section" aria-label="Books finished">
      <h2 className="mini-title">Books finished</h2>
      <p className="mini-line">{finishedSummary(books, finished.length)}</p>
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const answer = usePolled(booksRequest, BOOKS_POLL_MS);
    const books = answer?.books ?? null;
    if (!books) return { data: null, relevant: false };
    const finished = uniqueBooks(books.recently_finished);
    return { data: { books, finished, readingCount: uniqueBooks(books.currently_reading).length, now }, relevant: finished.length > 0, showWhenAlways: true };
  },
  Mini,
  Medium: Full,
  Full,
});
