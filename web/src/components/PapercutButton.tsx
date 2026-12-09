import { useEffect, useRef, useState } from "react";

import { addPapercut } from "../api/papercuts";
import { deviceKind } from "../deviceKind";
import { runningBuild } from "../hooks/useAutoReload";
import { recentCardEvents } from "../hooks/useCardEvents";

const DEBOUNCE_MS = 1500;
const TOAST_MS = 2500;

/**
 * Footer papercut button: one tap logs "this annoyed me" with the screen, the card last touched,
 * the device kind, the build and the last few UI events; the one-line note is optional. Hidden on
 * the wall tablet (kiosk). A second tap within 1.5 s is ignored.
 */
export function PapercutButton({ screen }: { screen: string }) {
  const [kind] = useState(deviceKind);
  const [text, setText] = useState("");
  const [toast, setToast] = useState<string | null>(null);
  const last = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  if (kind === "kiosk") return null;

  function say(message: string) {
    setToast(message);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setToast(null), TOAST_MS);
  }

  async function log() {
    const now = Date.now();
    if (now - last.current < DEBOUNCE_MS) return;
    last.current = now;
    const events = recentCardEvents(5);
    try {
      await addPapercut({
        text: text.trim() || null,
        screen,
        card: events.at(-1)?.card ?? null,
        device_kind: kind,
        build_version: runningBuild(),
        events,
      });
      setText("");
      say("Papercut logged");
    } catch {
      say("Could not log it");
    }
  }

  return (
    <footer className="papercut" aria-label="Papercut">
      <input
        className="papercut-text"
        type="text"
        maxLength={200}
        value={text}
        placeholder="what annoyed you? (optional)"
        aria-label="Papercut note"
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") void log();
        }}
      />
      <button className="papercut-btn" type="button" onClick={() => void log()}>
        Papercut
      </button>
      {toast && (
        <span className="papercut-toast" role="status">
          {toast}
        </span>
      )}
    </footer>
  );
}
