import { useEffect } from "react";

const CHECK_MS = 5 * 60_000;
const QUIET_MS = 30_000;
const GUARD_MS = 10 * 60_000;
const POLL_MS = 5_000;
const STORAGE_KEY = "homeserver.lastAutoReload";
const SCRIPT_RE =
  /<script[^>]*type="module"[^>]*src="[^"]*\/(assets\/[^"/]+\.js)"/i;

/** The hashed script of an app page, e.g. `assets/index-C7JDJGlN.js`; null if it is not our page. */
export function buildIdFromHtml(html: string): string | null {
  return SCRIPT_RE.exec(html)?.[1] ?? null;
}

export function runningBuild(): string | null {
  const src = document
    .querySelector<HTMLScriptElement>('script[type="module"][src*="assets/"]')
    ?.getAttribute("src");
  return src ? buildIdFromHtml(`<script type="module" src="${src}">`) : null;
}

async function fetchIndex(): Promise<string> {
  const response = await fetch("/", { cache: "no-store" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.text();
}

const reloadPage = (): void => window.location.reload(); // module level: stable effect deps

export interface AutoReloadOptions {
  currentBuild?: string | null;
  fetchHtml?: () => Promise<string>;
  reload?: () => void;
}

/**
 * Reloads the page when the hub serves a newer build than the one running, so a wall tablet never
 * keeps showing old code. It waits for 30 s without input (or a hidden tab) and reloads at most
 * once per 10 minutes; any failed or unrecognisable answer is ignored.
 */
export function useAutoReload(options: AutoReloadOptions = {}): void {
  const { currentBuild, fetchHtml = fetchIndex, reload = reloadPage } = options;

  useEffect(() => {
    const build = currentBuild === undefined ? runningBuild() : currentBuild;
    if (!build) return; // dev server or unknown build: nothing to compare with

    let lastInput = Date.now();
    let pending = false;
    let stopped = false;

    const lastReload = (): number =>
      Number(sessionStorage.getItem(STORAGE_KEY) ?? 0) || 0;

    const maybeReload = () => {
      if (!pending || stopped) return;
      const now = Date.now();
      if (now - lastReload() < GUARD_MS) return;
      const hidden = document.visibilityState === "hidden";
      if (!hidden && now - lastInput < QUIET_MS) return;
      stopped = true;
      sessionStorage.setItem(STORAGE_KEY, String(now));
      reload();
    };

    const check = async () => {
      if (stopped || document.visibilityState === "hidden") return;
      try {
        const served = buildIdFromHtml(await fetchHtml());
        if (served && served !== build) {
          pending = true;
          maybeReload();
        }
      } catch {
        // hub down or offline: never reload because of it
      }
    };

    const onInput = () => {
      lastInput = Date.now();
    };
    const onVisibility = () => {
      if (document.visibilityState === "hidden") maybeReload();
      else void check();
    };

    const inputEvents = ["pointerdown", "touchstart", "keydown"];
    inputEvents.forEach((e) =>
      document.addEventListener(e, onInput, { passive: true }),
    );
    document.addEventListener("visibilitychange", onVisibility);
    const checkTimer = setInterval(() => void check(), CHECK_MS);
    const pollTimer = setInterval(maybeReload, POLL_MS);

    return () => {
      stopped = true;
      clearInterval(checkTimer);
      clearInterval(pollTimer);
      inputEvents.forEach((e) => document.removeEventListener(e, onInput));
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [currentBuild, fetchHtml, reload]);
}
