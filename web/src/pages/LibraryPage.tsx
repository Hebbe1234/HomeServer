import { useEffect, useState } from "react";

import {
  fetchLibrary,
  renewLoan,
  type Library,
  type Loan,
  type LoanForecast,
  type RenewResult,
  type Reservation,
} from "../api/library";
import { SourcePage } from "../components/SourcePage";
import { formatDate, formatDayMonth, isoDate } from "../format";
import { useGuest } from "../hooks/useGuest";
import { isDueSoon } from "../libraryDue";
import { registerSourcePage } from "./registry";

function dayNumber(iso: string): number {
  const [y = 0, m = 1, d = 1] = iso.slice(0, 10).split("-").map(Number);
  return Date.UTC(y, m - 1, d) / 86_400_000;
}

function plural(n: number, one: string, many: string = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

function weekdayDate(iso: string): string {
  return `${formatDate(iso).weekdayShort} ${formatDayMonth(iso)}`;
}

function dueWording(due: string, today: string): { text: string; late: boolean } {
  const diff = dayNumber(due) - dayNumber(today);
  if (diff < 0) return { text: `overdue by ${plural(-diff, "day")}`, late: true };
  if (diff === 0) return { text: "due today", late: false };
  return { text: `in ${plural(diff, "day")}`, late: false };
}

function renewalLine(loan: Loan): string | null {
  if (loan.renewable === true) return "Renewable";
  if (loan.renewable === false) {
    const reserved = loan.renewal_reasons?.some((r) => /reserved/i.test(r));
    return reserved ? "Not renewable, reserved by someone else" : "Not renewable";
  }
  return null;
}

const REFUSALS: Record<string, string> = {
  deniedReserved: "reserved by someone else",
  deniedMaxRenewalsReached: "no renewals left",
  deniedLoanerIsBlocked: "your library card is blocked",
  loginFailed: "the library login is not working",
};

function renewalMessage(result: RenewResult): string {
  if (!result.renewed) {
    const why = result.reasons.map((r) => REFUSALS[r]).find(Boolean);
    return `Not renewed: ${why ?? "the library refused"}`;
  }
  if (!result.due || result.due <= result.previous_due) return "The due date did not change";
  return `Renewed, now due ${weekdayDate(result.due)}`;
}

function RenewControl({ loan, onRenewed }: { loan: Loan; onRenewed: () => void }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const renew = async () => {
    setBusy(true);
    setMessage(null);
    try {
      setMessage(renewalMessage(await renewLoan(loan.id)));
      onRenewed();
    } catch {
      setMessage("Could not confirm the renewal. Check the due date before trying again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      {loan.renewable === true && (
        <button
          type="button"
          className="lib-renew"
          disabled={busy}
          aria-label={`Renew ${loan.title}`}
          onClick={() => void renew()}
        >
          {busy ? "Renewing…" : "Renew"}
        </button>
      )}
      {message && <p role="status">{message}</p>}
    </>
  );
}

function forecastChip(
  forecast: LoanForecast | null | undefined,
): { cls: string; text: string } | null {
  if (!forecast) return null;
  if (forecast.verdict === "on_pace") {
    const finish = forecast.finish_date
      ? `, finish about ${formatDayMonth(forecast.finish_date)}`
      : "";
    return { cls: "lib-chip lib-chip-ok", text: `On pace${finish}` };
  }
  if (forecast.verdict === "behind") return { cls: "lib-chip lib-chip-behind", text: "Behind" };
  return { cls: "lib-chip", text: "Unknown pace" };
}

function summary(library: Library): string {
  const parts = [plural(library.loans.length, "loan")];
  if (library.next_due) parts.push(`next due ${weekdayDate(library.next_due)}`);
  if (library.overdue_count > 0) parts.push(`${library.overdue_count} overdue`);
  if (library.reservations.length > 0) {
    parts.push(plural(library.reservations.length, "reservation"));
    parts.push(library.ready_count > 0 ? `${library.ready_count} ready` : "none ready");
  }
  return parts.join(", ");
}

function LoanItem({
  loan,
  today,
  onRenewed,
}: {
  loan: Loan;
  today: string;
  onRenewed?: (() => void) | undefined;
}) {
  const due = dueWording(loan.due, today);
  const renewal = renewalLine(loan);
  const chip = forecastChip(loan.loan_forecast);
  const renewBy = loan.loan_forecast?.verdict === "behind" ? loan.loan_forecast.renew_by : null;
  return (
    <li className={isDueSoon(loan.due, today) ? "lib-item lib-item-soon" : "lib-item"}>
      <h3 className="lib-item-title">{loan.title}</h3>
      {loan.author && <p>{loan.author}</p>}
      <p className={due.late ? "lib-accent" : undefined}>
        Due {weekdayDate(loan.due)}, {due.text}
      </p>
      {loan.loan_date && <p>Borrowed {formatDayMonth(loan.loan_date)}</p>}
      {loan.loan_type === "interlibrary" && (
        <p>
          <span className="lib-tag">Interlibrary loan</span>
        </p>
      )}
      {loan.missing_on_storygraph && (
        <p>
          <span className="lib-tag">Not on StoryGraph yet</span>
        </p>
      )}
      {chip && (
        <p>
          <span className={chip.cls}>{chip.text}</span>
          {renewBy && (
            <span className="lib-accent"> Renew by {formatDate(renewBy).weekdayShort}</span>
          )}
        </p>
      )}
      {renewal && <p>{renewal}</p>}
      {onRenewed && <RenewControl loan={loan} onRenewed={onRenewed} />}
    </li>
  );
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

export function LibraryView({
  library,
  now,
  onRenewed,
}: {
  library: Library;
  now: Date;
  /** Given when loans may be renewed from here; absent in guest mode. */
  onRenewed?: (() => void) | undefined;
}) {
  const today = isoDate(now);
  const loans = [...library.loans].sort((a, b) => a.due.localeCompare(b.due));
  return (
    <SourcePage
      label="Library"
      updatedAt={library.as_of}
      now={now}
      stale={library.stale}
      empty={loans.length === 0 && library.reservations.length === 0}
    >
      <p className="lib-summary">{summary(library)}</p>
      {loans.length > 0 && (
        <section className="lib-section" aria-labelledby="lib-loans">
          <h2 id="lib-loans">Loans</h2>
          <ul className="lib-list">
            {loans.map((loan) => (
              <LoanItem key={loan.id} loan={loan} today={today} onRenewed={onRenewed} />
            ))}
          </ul>
        </section>
      )}
      {library.reservations.length > 0 && (
        <section className="lib-section" aria-labelledby="lib-reservations">
          <h2 id="lib-reservations">Reservations</h2>
          <ul className="lib-list">
            {library.reservations.map((r) => (
              <ReservationItem key={r.id} item={r} />
            ))}
          </ul>
        </section>
      )}
    </SourcePage>
  );
}

export function LibraryPage() {
  const [library, setLibrary] = useState<Library | null>(null);
  const [failed, setFailed] = useState(false);
  const [now] = useState(() => new Date());
  const { guestOn } = useGuest();

  const reload = () => {
    // A failed reload keeps the list: the renewal message is already on screen.
    fetchLibrary().then(setLibrary, () => {});
  };

  useEffect(() => {
    const controller = new AbortController();
    fetchLibrary(controller.signal).then(
      (data) => {
        setLibrary(data);
        setFailed(false);
      },
      () => {
        if (!controller.signal.aborted) setFailed(true);
      },
    );
    return () => controller.abort();
  }, []);

  if (library && !failed) {
    return <LibraryView library={library} now={now} onRenewed={guestOn ? undefined : reload} />;
  }
  return <SourcePage label="Library" now={now} error={failed} empty={false} />;
}

registerSourcePage({ id: "library", label: "Library", Page: LibraryPage, entry: "card" });
