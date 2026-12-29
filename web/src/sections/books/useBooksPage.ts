import { fetchBooks, type Book, type Books } from "../../api/books";
import { shared } from "../shared";

export const BOOKS_POLL_MS = 30 * 60_000;

/** The hub answers 404 when nothing is imported: that is `books: null`, not a failure. */
export interface BooksAnswer {
  books: Books | null;
}

const request = shared<BooksAnswer>(async () => ({ books: await fetchBooks() }));

export const useBooksOutcome = request.useOutcome;
export const booksRequest = request.load;

/** The same book can be stored twice under different edition ids; keep the first of each title+authors. */
export function uniqueBooks(books: Book[]): Book[] {
  const seen = new Set<string>();
  return books.filter((b) => {
    const key = `${b.title.toLowerCase()}|${b.authors.join(",")}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}
