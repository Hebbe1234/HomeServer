import { useId, useState } from "react";

import { renewLoan, type Library, type Loan } from "../../api/library";
import { formatDate, formatDayMonth, isoDate } from "../../format";
import { isDueSoon } from "../../libraryDue";
import { useSectionGuest, useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { LibraryHeader } from "./LibraryHeader";
import { dueWording, forecastChip, plural, renewalLine, renewalMessage, weekdayDate } from "./words";
import { useLibraryPage } from "./useLibraryPage";

interface Data {
  library: Library;
  now: Date;
  changed: () => void;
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
        <button type="button" className="lib-renew" disabled={busy} aria-label={`Renew ${loan.title}`} onClick={() => void renew()}>
          {busy ? "Renewing…" : "Renew"}
        </button>
      )}
      {message && <p role="status">{message}</p>}
    </>
  );
}

function LoanItem({ loan, today, onRenewed }: { loan: Loan; today: string; onRenewed?: (() => void) | undefined }) {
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
          {renewBy && <span className="lib-accent"> Renew by {formatDate(renewBy).weekdayShort}</span>}
        </p>
      )}
      {renewal && <p>{renewal}</p>}
      {onRenewed && <RenewControl loan={loan} onRenewed={onRenewed} />}
    </li>
  );
}

function Full({ data: { library, now, changed } }: ViewProps<Data>) {
  const heading = useId();
  const { guestOn } = useSectionGuest();
  const today = isoDate(now);
  const loans = [...library.loans].sort((a, b) => a.due.localeCompare(b.due));
  return (
    <>
      <LibraryHeader library={library} now={now} />
      <section className="lib-section" aria-labelledby={heading}>
        <h2 id={heading}>Loans</h2>
        <ul className="lib-list">
          {loans.map((loan) => (
            <LoanItem key={loan.id} loan={loan} today={today} onRenewed={guestOn ? undefined : changed} />
          ))}
        </ul>
      </section>
    </>
  );
}

function Mini({ data: { library } }: ViewProps<Data>) {
  return (
    <section className="mini-section" aria-label="Library loans">
      <h2 className="mini-title">Library loans</h2>
      <p className="mini-line">{plural(library.loans.length, "loan")}</p>
      {library.next_due && <p className="mini-line">Next due {weekdayDate(library.next_due)}</p>}
      {library.overdue_count > 0 && <p className="mini-line">{library.overdue_count} overdue</p>}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const { library, changed } = useLibraryPage();
    return {
      data: library ? { library, now, changed } : null,
      relevant: library !== null && library.loans.length > 0,
      showWhenAlways: true,
    };
  },
  Mini,
  Medium: Full,
  Full,
});
