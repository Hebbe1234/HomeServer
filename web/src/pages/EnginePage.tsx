import { useEffect, useRef, useState } from "react";

import { fetchEngineEvents, fetchEngineLamps, type EngineEvent, type EngineLamps } from "../api/engine";
import { BackLink } from "../components/SourcePage";
import { formatClock } from "../format";

const DAY_POLL_MS = 5_000;
const NIGHT_POLL_MS = 15_000;
const KEEP = 100;

/** After 00:00 local (until 06:00) the page dims and polls more slowly. */
function isNight(now: Date): boolean {
  return now.getHours() < 6;
}

function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function clock(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : formatClock(d);
}

/** The engine room: a quiet live feed of what the hub does, a lamp per source and the box vitals. */
export default function EnginePage() {
  const [events, setEvents] = useState<EngineEvent[]>([]);
  const [fresh, setFresh] = useState<ReadonlySet<string>>(new Set());
  const [lamps, setLamps] = useState<EngineLamps | null>(null);
  const [night, setNight] = useState(() => isNight(new Date()));
  const seen = useRef<Set<string> | null>(null);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;

    const poll = async () => {
      timer = undefined;
      if (stopped || document.hidden) return; // resumed by visibilitychange
      const [feed, lampsNow] = await Promise.allSettled([fetchEngineEvents(), fetchEngineLamps()]);
      if (stopped) return;
      if (lampsNow.status === "fulfilled") setLamps(lampsNow.value);
      if (feed.status === "fulfilled") {
        const incoming = feed.value;
        const known = seen.current;
        const added = known ? incoming.filter((e) => !known.has(e.id)).map((e) => e.id) : [];
        setEvents((old) => {
          const ids = new Set(incoming.map((e) => e.id));
          return [...incoming, ...old.filter((e) => !ids.has(e.id))].slice(0, KEEP);
        });
        setFresh(prefersReducedMotion() ? new Set() : new Set(added));
        seen.current = new Set([...(known ?? []), ...incoming.map((e) => e.id)]);
      }
      const now = new Date();
      setNight(isNight(now));
      timer = setTimeout(poll, isNight(now) ? NIGHT_POLL_MS : DAY_POLL_MS);
    };

    const onVisibility = () => {
      if (document.hidden || timer !== undefined) return;
      void poll();
    };

    void poll();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stopped = true;
      if (timer !== undefined) clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);

  const vitals = lamps?.vitals ?? null;
  const vitalParts = vitals
    ? [
        vitals.disk_free_gb !== null && `${vitals.disk_free_gb} GB free`,
        vitals.mem_used_pct !== null && `memory ${vitals.mem_used_pct}%`,
        vitals.load1 !== null && `load ${vitals.load1}`,
      ].filter(Boolean)
    : [];

  return (
    <div className={night ? "source-page engine-page engine-night" : "source-page engine-page"}>
      <header className="source-head">
        <BackLink />
        <h1 className="source-title">Engine room</h1>
      </header>
      <div className="engine-grid">
        <ol className="engine-feed" aria-label="What the hub did lately">
          {events.map((e) => (
            <li key={e.id} className={["engine-row", fresh.has(e.id) ? "engine-row-new" : "", e.ok ? "" : "engine-row-bad"].join(" ").trim()}>
              <span className="engine-time">{clock(e.at)}</span> <span className="engine-label">{e.label}</span>
              {e.detail && <span className="engine-detail"> {e.detail}</span>}
            </li>
          ))}
        </ol>
        <aside className="engine-side">
          {lamps && lamps.sources.length > 0 && (
            <ul className="engine-lamps" aria-label="Sources">
              {lamps.sources.map((l) => (
                <li key={l.name} data-testid={`lamp-${l.name}`} className={`engine-lamp engine-lamp-${l.state}`} title={l.last_ok_at ? `last ok ${clock(l.last_ok_at)}` : "never ok"}>
                  {l.name}
                </li>
              ))}
            </ul>
          )}
          {vitalParts.length > 0 && <p className="engine-vitals">{vitalParts.join(" · ")}</p>}
          {lamps?.next_run && (
            <p className="engine-next">
              Next run: {lamps.next_run.source} at {clock(lamps.next_run.at)}
            </p>
          )}
        </aside>
      </div>
    </div>
  );
}
