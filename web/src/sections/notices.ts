// What each page says when its sections have nothing to draw: the hub is down, or has nothing.
import { createElement } from "react";

import { uniqueBooks, useBooksOutcome } from "./books/useBooksPage";
import { useDevOutcome } from "./dev/useDevActivity";
import { useEditionOutcome } from "./edition/useEditionPage";
import { skillRequest } from "./forecast/request";
import { useGapsOutcome } from "./gaps/useGaps";
import { goalsRequest } from "./goals/request";
import { inboxRequest } from "./inbox/request";
import { useReadingOutcome } from "./instapaper/useReadingList";
import { useLibraryOutcome } from "./library/useLibraryPage";
import { devicesRequest } from "./network/useNetwork";
import { useNotesOutcome } from "./notes/useNotes";
import { useOrdersOutcome } from "./orders/useOrdersPage";
import { PageNotice } from "./PageNotice";
import { parcelsRequest } from "./parcels/useParcelList";
import type { Outcome } from "./shared";
import { useTriageOutcome } from "./triage/useTriagePage";
import { tripsRequest } from "./trips/useTrips";
import { whatsOnRequest } from "./whatson/request";
import { isEmptyBudget, useBudgetOutcome } from "./ynab/useBudgetPage";

function notice<T>(label: string, useOutcome: () => Outcome<T>, isEmpty?: (value: T) => boolean, emptyText?: string) {
  return function Notice() {
    return createElement(PageNotice<T>, { label, outcome: useOutcome(), isEmpty, emptyText });
  };
}

export const BooksNotice = notice(
  "Books",
  useBooksOutcome,
  ({ books }) => books === null || uniqueBooks(books.currently_reading).length + uniqueBooks(books.recently_finished).length === 0,
  "No books imported yet",
);
export const DevNotice = notice("Dev", useDevOutcome);
export const EditionNotice = notice(
  "The Edition",
  useEditionOutcome,
  (v) => v.edition === null,
  "No edition today. It is off, or not built yet (06:30).",
);
export const GapsNotice = notice("Data completeness", useGapsOutcome, (v) => v.sources.length === 0, "No scheduled sources");
export const GoalsNotice = notice("Goals", goalsRequest.useOutcome, (v) => v.length === 0, "No goals yet. Ask Claude to add one.");
export const InboxNotice = notice("Inbox", inboxRequest.useOutcome, (v) => v.length === 0, "The inbox is empty");
export const InstapaperNotice = notice(
  "Instapaper",
  useReadingOutcome,
  (v) => v.items.length === 0 && v.rescued.length === 0,
  "Nothing saved in Instapaper.",
);
export const LibraryNotice = notice("Library", useLibraryOutcome, (v) => v.loans.length === 0 && v.reservations.length === 0);
// An empty list is said by the online devices section.
export const NetworkNotice = notice("Network", devicesRequest.useOutcome);
export const NotesNotice = notice("Notes", useNotesOutcome, (v) => v.length === 0, "No notes indexed yet.");
export const OrdersNotice = notice("Standing orders", useOrdersOutcome, (v) => v.groups.length === 0, "No promises yet");
export const ParcelsNotice = notice("Parcels", parcelsRequest.useOutcome);
export const TriageNotice = notice("Triage", useTriageOutcome, (v) => v.tasks.length === 0, "Nothing to triage");
export const TripsNotice = notice("Trips", tripsRequest.useOutcome);
export const WeatherNotice = notice(
  "Weather",
  skillRequest.useOutcome,
  (v) => !v.enough_data || v.variables.length === 0,
  "No forecast report card yet",
);
export const WhatsOnNotice = notice("What's on", whatsOnRequest.useOutcome, (v) => v.events.length === 0, "No events stored yet");
export const YnabNotice = notice("YNAB", useBudgetOutcome, isEmptyBudget, "No budget data yet");
