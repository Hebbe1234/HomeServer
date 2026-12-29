import type { ReactNode } from "react";

import { usePageArea } from "../PageData";

/** Whether this is drawn on one of the two Media pages. */
export function useOnMediaPages(): boolean {
  const area = usePageArea();
  return area === "media" || area === "media-storage";
}

/** The dark look of the Media page, for a section placed on another page. */
export function MediaBox({ children }: { children: ReactNode }) {
  return useOnMediaPages() ? <>{children}</> : <div className="media-page media-box">{children}</div>;
}
