import type { Library } from "../api/library";
import { formatAge } from "../age";
import { formatDayMonth, isoDate } from "../format";
import { isDueSoon } from "../libraryDue";

interface Props {
  library: Library;
  now: Date;
}

const MAX_LOANS = 4;

/** The hub sometimes only has a record number instead of a title. */
function titleOf(title: string): string {
  return /^\d+$/.test(title.trim()) || title.trim() === "" ? "Title unavailable" : title;
}

export function LibraryNote({ library, now }: Props) {
  const loans = [...library.loans].sort((a, b) => a.due.localeCompare(b.due));
  const shown = loans.slice(0, MAX_LOANS);
  const more = loans.length - shown.length;
  const today = isoDate(now);
  const ready = library.reservations.filter((r) => r.state === "ready");

  return (
    <section className="library" aria-label="Library">
      <h2 className="library-heading">
        <a className="library-link" href="#/s/library">
          Library <span className="library-count">{loans.length}</span> ›
        </a>
      </h2>
      {library.overdue_count > 0 && (
        <p className="library-overdue">
          {library.overdue_count} overdue
        </p>
      )}
      {loans.length === 0 ? (
        <p className="library-empty">Nothing borrowed</p>
      ) : (
        <ul className="library-loans">
          {shown.map((loan) => (
            <li key={loan.id} className={
                loan.overdue
                  ? "library-loan library-late"
                  : isDueSoon(loan.due, today)
                    ? "library-loan library-soon"
                    : "library-loan"
              }>
              <span className="library-due">{formatDayMonth(loan.due)}</span>{" "}
              <span className="library-title">{titleOf(loan.title)}</span>
            </li>
          ))}
          {more > 0 && <li className="library-more">+{more} more</li>}
        </ul>
      )}
      {library.reservations_total > 0 && (
        <p className="library-reserved">
          {library.ready_count > 0 ? (
            <strong>{library.ready_count} ready to pick up</strong>
          ) : (
            "None ready to pick up"
          )}
          {" · "}
          {library.reservations_total} reserved
        </p>
      )}
      {ready.map((r) => (
        <p key={r.id} className="library-ready">
          {titleOf(r.title)}
          {r.pickup_by ? ` — by ${formatDayMonth(r.pickup_by)}` : ""}
        </p>
      ))}
      {library.errand_walk && <p className="library-errand">{library.errand_walk}</p>}
      {library.stale && (
        <div className="note note-stale">Library: {formatAge(library.as_of, now)} old</div>
      )}
    </section>
  );
}
