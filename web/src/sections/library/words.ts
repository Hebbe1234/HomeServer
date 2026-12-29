import type { Library, Loan, LoanForecast, RenewResult } from "../../api/library";
import { formatDate, formatDayMonth } from "../../format";

function dayNumber(iso: string): number {
  const [y = 0, m = 1, d = 1] = iso.slice(0, 10).split("-").map(Number);
  return Date.UTC(y, m - 1, d) / 86_400_000;
}

export function plural(n: number, one: string, many: string = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

export function weekdayDate(iso: string): string {
  return `${formatDate(iso).weekdayShort} ${formatDayMonth(iso)}`;
}

export function dueWording(due: string, today: string): { text: string; late: boolean } {
  const diff = dayNumber(due) - dayNumber(today);
  if (diff < 0) return { text: `overdue by ${plural(-diff, "day")}`, late: true };
  if (diff === 0) return { text: "due today", late: false };
  return { text: `in ${plural(diff, "day")}`, late: false };
}

export function renewalLine(loan: Loan): string | null {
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

export function renewalMessage(result: RenewResult): string {
  if (!result.renewed) {
    const why = result.reasons.map((r) => REFUSALS[r]).find(Boolean);
    return `Not renewed: ${why ?? "the library refused"}`;
  }
  if (!result.due || result.due <= result.previous_due) return "The due date did not change";
  return `Renewed, now due ${weekdayDate(result.due)}`;
}

export function forecastChip(forecast: LoanForecast | null | undefined): { cls: string; text: string } | null {
  if (!forecast) return null;
  if (forecast.verdict === "on_pace") {
    const finish = forecast.finish_date ? `, finish about ${formatDayMonth(forecast.finish_date)}` : "";
    return { cls: "lib-chip lib-chip-ok", text: `On pace${finish}` };
  }
  if (forecast.verdict === "behind") return { cls: "lib-chip lib-chip-behind", text: "Behind" };
  return { cls: "lib-chip", text: "Unknown pace" };
}

export function summary(library: Library): string {
  const parts = [plural(library.loans.length, "loan")];
  if (library.next_due) parts.push(`next due ${weekdayDate(library.next_due)}`);
  if (library.overdue_count > 0) parts.push(`${library.overdue_count} overdue`);
  if (library.reservations.length > 0) {
    parts.push(plural(library.reservations.length, "reservation"));
    parts.push(library.ready_count > 0 ? `${library.ready_count} ready` : "none ready");
  }
  return parts.join(", ");
}
