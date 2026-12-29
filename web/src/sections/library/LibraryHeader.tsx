import type { Library } from "../../api/library";
import { formatAge } from "../../age";
import { summary } from "./words";

/** What the Library page said above its lists: the summary, when it was read and whether it is old. */
export function LibraryHeader({ library, now }: { library: Library; now: Date }) {
  return (
    <>
      <p className="lib-summary">{summary(library)}</p>
      <p className="source-updated">Updated {formatAge(library.as_of, now)} ago</p>
      {library.stale && (
        <p className="source-stale" role="status">
          This data is out of date.
        </p>
      )}
    </>
  );
}
