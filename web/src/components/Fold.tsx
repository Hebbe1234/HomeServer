import { useContext, type ReactNode } from "react";

import { FoldsStartOpen } from "../sections/foldsStartOpen";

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
  const startOpen = useContext(FoldsStartOpen);
  return (
    <details className="fold" open={defaultOpen || startOpen || undefined}>
      <summary className="fold-summary">
        <h2 className="fold-title">{title}</h2>
        {attention && <span className="fold-attn" role="img" aria-label="needs attention" />}
        {status && <span className="fold-status">{status}</span>}
      </summary>
      <div className="fold-body">
        {/* Only the section's own fold: the ones inside it start as usual. */}
        <FoldsStartOpen.Provider value={false}>{children}</FoldsStartOpen.Provider>
      </div>
    </details>
  );
}
