import { useState } from "react";

import { formatAge } from "../../age";
import { sectionHref } from "../../route";
import { usePageArea } from "../PageData";
import { errorText } from "./requests";

/** Copies that list tokens (tokens and feed) load again after a change in one of them. */
export const TOKENS_CHANGED = "access-tokens";
export const MEDIUM_ROWS = 5;

export function when(iso: string | null, now: Date): string {
  return iso === null ? "never" : `${formatAge(iso, now)} ago`;
}

/** The latest of some times, or null when there is none. */
export function latest(times: (string | null)[]): string | null {
  return times.reduce<string | null>(
    (best, t) => (t !== null && (best === null || Date.parse(t) > Date.parse(best)) ? t : best),
    null,
  );
}

export function Confirm({ label, onConfirm }: { label: string; onConfirm: () => void }) {
  const [asking, setAsking] = useState(false);
  if (!asking) {
    return (
      <button className="adm-btn" type="button" aria-label={`Revoke ${label}`} onClick={() => setAsking(true)}>
        Revoke
      </button>
    );
  }
  return (
    <>
      <button className="adm-btn" type="button" aria-label={`Confirm revoke ${label}`} onClick={onConfirm}>
        Really revoke
      </button>
      <button className="adm-btn" type="button" onClick={() => setAsking(false)}>
        Cancel
      </button>
    </>
  );
}

/** Runs a change on the hub; a refusal stays in the section until a change works. */
export function useChange(changed: () => void) {
  const [problem, setProblem] = useState<string | null>(null);
  const run = (action: () => Promise<void>) => {
    action().then(
      () => {
        setProblem(null);
        changed();
      },
      (e: unknown) => setProblem(errorText(e)),
    );
  };
  return { problem, setProblem, run };
}

export function Problem({ text }: { text: string | null }) {
  return text ? (
    <p className="failure" role="alert">
      {text}
    </p>
  ) : null;
}

export function MoreLink({ id, count }: { id: string; count: number }) {
  return count > 0 ? <a href={sectionHref(id)}>{count} more</a> : null;
}

/** The short form of the page's sign-in text, for a section placed elsewhere. */
export function SignIn({ title }: { title: string }) {
  return (
    <section className="mini-section" aria-label={title}>
      <h2 className="mini-title">{title}</h2>
      <p className="mini-line">Sign in with Google to manage access</p>
    </section>
  );
}

/** On the Access page the page itself says that signing in is needed. */
export function useRelevant(signin: boolean): boolean {
  const own = usePageArea() === "access";
  return !(signin && own);
}
