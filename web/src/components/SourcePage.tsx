import type { ReactNode } from "react";

import { formatAge } from "../age";
import { formatClock } from "../format";

export function BackLink() {
  return (
    <a className="back-link" href="#/">
      ← Today
    </a>
  );
}

interface Props {
  label: string;
  /** When the source data was last refreshed (ISO), if known. */
  updatedAt?: string | null;
  now: Date;
  stale?: boolean;
  /** The source could not be reached; the content slot is replaced by the error state. */
  error?: boolean;
  empty?: boolean;
  /** Wording for the empty state. */
  emptyText?: string;
  children?: ReactNode;
}

/** Shared template for every source page: header, updated line, stale banner, content, empty and error states. */
export function SourcePage({ label, updatedAt, now, stale, error, empty, emptyText, children }: Props) {
  const age = updatedAt ? formatAge(updatedAt, now) : null;
  return (
    <div className="source-page">
      <header className="source-head">
        <BackLink />
        <h1 className="source-title">{label}</h1>
        {age && <p className="source-updated">Updated {age} ago</p>}
      </header>
      {stale && !error && (
        <p className="source-stale" role="status">
          This data is out of date.
        </p>
      )}
      {error ? (
        <p className="source-error" role="alert">
          Could not reach {label}
          {updatedAt ? `, showing the last data from ${formatClock(new Date(updatedAt))}` : ""}
        </p>
      ) : empty ? (
        <p className="empty">{emptyText ?? "Nothing here yet"}</p>
      ) : (
        children
      )}
    </div>
  );
}

export function NotFoundPage() {
  return (
    <div className="source-page">
      <header className="source-head">
        <BackLink />
        <h1 className="source-title">Page not found</h1>
      </header>
      <p className="empty">There is nothing at this address.</p>
    </div>
  );
}
