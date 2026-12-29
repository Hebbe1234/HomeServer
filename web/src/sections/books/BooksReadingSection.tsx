import type { Book, Books } from "../../api/books";
import { usePolled } from "../../hooks/usePolled";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { BookList, BooksHeader } from "./BookList";
import { BOOKS_POLL_MS, booksRequest, uniqueBooks } from "./useBooksPage";

interface Data {
  books: Books;
  reading: Book[];
  finishedCount: number;
  now: Date;
}

function Full({ data: { books, reading, finishedCount, now } }: ViewProps<Data>) {
  return (
    <>
      <BooksHeader books={books} finished={finishedCount} now={now} />
      <BookList heading="Currently reading" books={reading} />
    </>
  );
}

function Mini({ data: { reading } }: ViewProps<Data>) {
  return (
    <section className="mini-section" aria-label="Reading now">
      <h2 className="mini-title">Reading now</h2>
      {reading.slice(0, 2).map((b) => (
        <p key={`${b.title}|${b.authors.join(",")}`} className="mini-line">
          {b.title}
        </p>
      ))}
      {reading.length > 2 && <p className="mini-line">and {reading.length - 2} more</p>}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const answer = usePolled(booksRequest, BOOKS_POLL_MS);
    const books = answer?.books ?? null;
    if (!books) return { data: null, relevant: false };
    const reading = uniqueBooks(books.currently_reading);
    return {
      data: { books, reading, finishedCount: uniqueBooks(books.recently_finished).length, now },
      relevant: reading.length > 0,
      showWhenAlways: true,
    };
  },
  Mini,
  Medium: Full,
  Full,
});
