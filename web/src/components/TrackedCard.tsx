import type { ReactNode } from "react";

import { useCardEvents } from "../hooks/useCardEvents";

/** Reports that a card was seen (more than a second, half visible) or tapped. No visual effect. */
export function TrackedCard({
  id,
  children,
}: {
  id: string;
  children: ReactNode;
}) {
  const { ref, send } = useCardEvents(id);
  return (
    <div ref={ref} onClickCapture={() => send("tapped")}>
      {children}
    </div>
  );
}
