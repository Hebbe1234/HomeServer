import type { ReactNode } from "react";

interface Props {
  title: string;
  /** One short line shown beside the title while the section is closed. */
  status?: string;
  /** Something in here needs the owner: shown as a dot on the closed heading. */
  attention?: boolean;
  defaultOpen?: boolean;
  children: ReactNode;
}

/** A section folded to one heading. Children stay mounted, so a closed panel keeps loading and can report its status. */
export function Fold({ title, status, attention = false, defaultOpen = false, children }: Props) {
  return (
    <details className="fold" open={defaultOpen || undefined}>
      <summary className="fold-summary">
        <span className="fold-title">{title}</span>
        {attention && <span className="fold-attn" role="img" aria-label="needs attention" />}
        {status && <span className="fold-status">{status}</span>}
      </summary>
      <div className="fold-body">{children}</div>
    </details>
  );
}
