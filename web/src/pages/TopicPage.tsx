import type { ReactNode } from "react";

import { BackLink } from "../components/SourcePage";

/** Shared shell for the topic pages: back link, heading, content. */
export function TopicPage({ label, children }: { label: string; children?: ReactNode }) {
  return (
    <div className="source-page">
      <header className="source-head">
        <BackLink />
        <h1 className="source-title">{label}</h1>
      </header>
      {children}
    </div>
  );
}
