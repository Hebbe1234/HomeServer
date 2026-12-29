// What each page says when its sections have nothing to draw: the hub is down, or has nothing.
import { createElement } from "react";

import { TRIAGE_POLL_MS } from "../hooks/useTriage";
import { uniqueBooks, useBooksOutcome, BOOKS_POLL_MS } from "./books/useBooksPage";
import { useDevOutcome, DEV_POLL_MS } from "./dev/useDevActivity";
import { useEditionOutcome, EDITION_POLL_MS } from "./edition/useEditionPage";
import { skillRequest, SKILL_POLL_MS } from "./forecast/request";
import { useGapsOutcome, GAPS_POLL_MS } from "./gaps/useGaps";
import { goalsRequest, GOALS_POLL_MS } from "./goals/request";
import { inboxRequest, INBOX_POLL_MS } from "./inbox/request";
import { useReadingOutcome, READING_POLL_MS } from "./instapaper/useReadingList";
import { useLibraryOutcome, LIBRARY_POLL_MS } from "./library/useLibraryPage";
import { devicesRequest, NETWORK_POLL_MS } from "./network/useNetwork";
import { useNotesOutcome, NOTES_POLL_MS } from "./notes/useNotes";
import { useOrdersOutcome, ORDERS_POLL_MS } from "./orders/useOrdersPage";
import { PageNotice } from "./PageNotice";
import { parcelsRequest, PARCELS_POLL_MS } from "./parcels/useParcelList";
import type { Outcome } from "./shared";
import { useTriageOutcome } from "./triage/useTriagePage";
import { tripsRequest, TRIPS_POLL_MS } from "./trips/useTrips";
import { whatsOnRequest, WHATS_ON_POLL_MS } from "./whatson/request";
import { isEmptyBudget, useBudgetOutcome, BUDGET_POLL_MS } from "./ynab/useBudgetPage";

function notice<T>(
  label: string,
  pollMs: number,
  useOutcome: () => Outcome<T>,
  isEmpty?: (value: T) => boolean,
  emptyText?: string,
) {
  return function Notice() {
    return createElement(PageNotice<T>, { label, pollMs, outcome: useOutcome(), isEmpty, emptyText });
  };
}

export const BooksNotice = notice(
  "Books", BOOKS_POLL_MS,
  useBooksOutcome,
  ({ books }) => books === null || uniqueBooks(books.currently_reading).length + uniqueBooks(books.recently_finished).length === 0,
  "No books imported yet",
);
export const DevNotice = notice("Dev", DEV_POLL_MS, useDevOutcome);
export const EditionNotice = notice(
  "The Edition", EDITION_POLL_MS,
  useEditionOutcome,
  (v) => v.edition === null,
  "No edition today. It is off, or not built yet (06:30).",
);
export const GapsNotice = notice("Data completeness", GAPS_POLL_MS, useGapsOutcome, (v) => v.sources.length === 0, "No scheduled sources");
export const GoalsNotice = notice("Goals", GOALS_POLL_MS, goalsRequest.useOutcome, (v) => v.length === 0, "No goals yet. Ask Claude to add one.");
export const InboxNotice = notice("Inbox", INBOX_POLL_MS, inboxRequest.useOutcome, (v) => v.length === 0, "The inbox is empty");
export const InstapaperNotice = notice(
  "Instapaper", READING_POLL_MS,
  useReadingOutcome,
  (v) => v.items.length === 0 && v.rescued.length === 0,
  "Nothing saved in Instapaper.",
);
export const LibraryNotice = notice("Library", LIBRARY_POLL_MS, useLibraryOutcome, (v) => v.loans.length === 0 && v.reservations.length === 0);
// An empty list is said by the online devices section.
export const NetworkNotice = notice("Network", NETWORK_POLL_MS, devicesRequest.useOutcome);
export const NotesNotice = notice("Notes", NOTES_POLL_MS, useNotesOutcome, (v) => v.length === 0, "No notes indexed yet.");
export const OrdersNotice = notice("Standing orders", ORDERS_POLL_MS, useOrdersOutcome, (v) => v.groups.length === 0, "No promises yet");
export const ParcelsNotice = notice("Parcels", PARCELS_POLL_MS, parcelsRequest.useOutcome);
export const TriageNotice = notice("Triage", TRIAGE_POLL_MS, useTriageOutcome, (v) => v.tasks.length === 0, "Nothing to triage");
export const TripsNotice = notice("Trips", TRIPS_POLL_MS, tripsRequest.useOutcome);
export const WeatherNotice = notice(
  "Weather", SKILL_POLL_MS,
  skillRequest.useOutcome,
  (v) => !v.enough_data || v.variables.length === 0,
  "No forecast report card yet",
);
export const WhatsOnNotice = notice("What's on", WHATS_ON_POLL_MS, whatsOnRequest.useOutcome, (v) => v.events.length === 0, "No events stored yet");
export const YnabNotice = notice("YNAB", BUDGET_POLL_MS, useBudgetOutcome, isEmptyBudget, "No budget data yet");
