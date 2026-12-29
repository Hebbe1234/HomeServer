import { useId } from "react";

import type { Library, Reservation } from "../../api/library";
import { usePolled } from "../../hooks/usePolled";
import { LIBRARY_POLL_MS } from "../../hooks/useLibrary";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { LibraryHeader } from "./LibraryHeader";
import { plural, weekdayDate } from "./words";
import { libraryRequest } from "./useLibraryPage";

interface Data {
  library: Library;
  now: Date;
}

function ReservationItem({ item }: { item: Reservation }) {
  const ready = item.state === "ready";
  return (
    <li className="lib-item">
      <h3 className="lib-item-title">{item.title}</h3>
      <p className={ready ? "lib-accent" : undefined}>{ready ? "Ready for pickup" : "Waiting"}</p>
      {ready && item.pickup_by && (
        <p>
          Pick up by {weekdayDate(item.pickup_by)}
          {item.pickup_branch ? ` at ${item.pickup_branch}` : ""}
        </p>
      )}
      {!ready && item.number_in_queue != null && <p>Number {item.number_in_queue} in the queue</p>}
    </li>
  );
}

function Full({ data: { library, now } }: ViewProps<Data>) {
  const heading = useId();
  return (
    <>
      {/* With no loans section to carry it, the summary stays with the reservations. */}
      {library.loans.length === 0 && <LibraryHeader library={library} now={now} />}
      <section className="lib-section" aria-labelledby={heading}>
        <h2 id={heading}>Reservations</h2>
        <ul className="lib-list">
          {library.reservations.map((r) => (
            <ReservationItem key={r.id} item={r} />
          ))}
        </ul>
      </section>
    </>
  );
}

function Mini({ data: { library } }: ViewProps<Data>) {
  return (
    <section className="mini-section" aria-label="Library reservations">
      <h2 className="mini-title">Library reservations</h2>
      <p className="mini-line">{plural(library.reservations.length, "reservation")}</p>
      <p className="mini-line">{library.ready_count > 0 ? `${library.ready_count} ready` : "None ready"}</p>
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const library = usePolled(libraryRequest, LIBRARY_POLL_MS);
    return {
      data: library ? { library, now } : null,
      relevant: library !== null && library.reservations.length > 0,
      showWhenAlways: true,
    };
  },
  Mini,
  Medium: Full,
  Full,
});
