import { uniqueBooks, useBooksOutcome } from "./useBooksPage";

/** The Books page's word when the hub cannot be reached, or nothing is imported. */
export function BooksNotice() {
  const { value, failed } = useBooksOutcome();
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach Books
      </p>
    );
  }
  if (value) {
    const b = value.books;
    if (b === null || uniqueBooks(b.currently_reading).length + uniqueBooks(b.recently_finished).length === 0) {
      return <p className="empty">No books imported yet</p>;
    }
  }
  return null;
}
