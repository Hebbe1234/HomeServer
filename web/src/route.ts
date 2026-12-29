import { useEffect, useState } from "react";

export type Route = { kind: "day" } | { kind: "admin" } | { kind: "arrange" } | { kind: "backlog" } | { kind: "access" } | { kind: "away" } | { kind: "awayDetails" } | { kind: "edition" } | { kind: "meals" } | { kind: "shipped" } | { kind: "engine" } | { kind: "parcels" } | { kind: "media"; view?: "storage" } | { kind: "triage" } | { kind: "inbox" } | { kind: "source"; id: string } | { kind: "topic"; id: string } | { kind: "person"; name: string } | { kind: "section"; id: string };

/** Parse a location hash: `#/` (or empty) is the Day screen, `#/s/<id>` a source page, `#/admin` the admin page. */
export function parseRoute(hash: string): Route {
  if (/^#\/admin\/?$/.test(hash)) return { kind: "admin" };
  if (/^#\/admin\/arrange\/?$/.test(hash)) return { kind: "arrange" };
  if (/^#\/backlog\/?$/.test(hash)) return { kind: "backlog" };
  if (/^#\/access\/?$/.test(hash)) return { kind: "access" };
  if (/^#\/triage\/?$/.test(hash)) return { kind: "triage" };
  if (/^#\/inbox\/?$/.test(hash)) return { kind: "inbox" };
  if (/^#\/edition\/?$/.test(hash)) return { kind: "edition" };
  if (/^#\/meals\/?$/.test(hash)) return { kind: "meals" };
  if (/^#\/shipped\/?$/.test(hash)) return { kind: "shipped" };
  if (/^#\/engine\/?$/.test(hash)) return { kind: "engine" };
  if (/^#\/parcels\/?$/.test(hash)) return { kind: "parcels" };
  // `#/s/letterboxd` was the Films page, which is part of Media now.
  if (/^#\/(media|s\/letterboxd)\/?$/.test(hash)) return { kind: "media" };
  if (/^#\/media\/storage\/?$/.test(hash)) return { kind: "media", view: "storage" };
  if (/^#\/away\/details\/?$/.test(hash)) return { kind: "awayDetails" };
  if (/^#\/away\/?$/.test(hash)) return { kind: "away" };
  const match = /^#\/s\/([^/?#]+)\/?$/.exec(hash);
  const raw = match?.[1];
  if (raw) {
    try {
      return { kind: "source", id: decodeURIComponent(raw) };
    } catch {
      return { kind: "source", id: raw };
    }
  }
  const topic = /^#\/t\/([^/?#]+)\/?$/.exec(hash)?.[1];
  if (topic) {
    try {
      return { kind: "topic", id: decodeURIComponent(topic) };
    } catch {
      return { kind: "topic", id: topic };
    }
  }
  const person = /^#\/p\/([^/?#]+)\/?$/.exec(hash)?.[1];
  if (person) {
    try {
      return { kind: "person", name: decodeURIComponent(person) };
    } catch {
      return { kind: "person", name: person };
    }
  }
  const section = /^#\/x\/([^/?#]+)\/?$/.exec(hash)?.[1];
  if (section) {
    try {
      return { kind: "section", id: decodeURIComponent(section) };
    } catch {
      return { kind: "section", id: section };
    }
  }
  return { kind: "day" };
}

export const ADMIN_HREF = "#/admin";
export const ARRANGE_HREF = "#/admin/arrange";
export const BACKLOG_HREF = "#/backlog";
export const ACCESS_HREF = "#/access";
export const TRIAGE_HREF = "#/triage";
export const INBOX_HREF = "#/inbox";
export const AWAY_HREF = "#/away";
export const AWAY_DETAILS_HREF = "#/away/details";
export const EDITION_HREF = "#/edition";
export const MEALS_HREF = "#/meals";
export const SHIPPED_HREF = "#/shipped";
export const ENGINE_HREF = "#/engine";
export const MEDIA_HREF = "#/media";
export const MEDIA_STORAGE_HREF = "#/media/storage";

export function sourceHref(id: string): string {
  return `#/s/${encodeURIComponent(id)}`;
}

export function topicHref(id: string): string {
  return `#/t/${encodeURIComponent(id)}`;
}

export function personHref(name: string): string {
  return `#/p/${encodeURIComponent(name)}`;
}

/** One section on its own, in full. */
export function sectionHref(id: string): string {
  return `#/x/${encodeURIComponent(id)}`;
}

/** The current route, following `hashchange` (browser back and the Android back gesture). */
export function useRoute(): Route {
  const [hash, setHash] = useState(() => window.location.hash);
  useEffect(() => {
    const onChange = () => setHash(window.location.hash);
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  const route = parseRoute(hash);
  const [prev, setPrev] = useState(route);
  // Keep a stable object while the route is unchanged.
  if (prev.kind !== route.kind || ((prev.kind === "source" || prev.kind === "topic" || prev.kind === "section") && route.kind === prev.kind && prev.id !== route.id) || (prev.kind === "media" && route.kind === "media" && prev.view !== route.view) || (prev.kind === "person" && route.kind === "person" && prev.name !== route.name)) {
    setPrev(route);
    return route;
  }
  return prev;
}

/** Escape on a source page goes back to the Day screen. */
export function useEscapeToDay(active: boolean): void {
  useEffect(() => {
    if (!active) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") window.location.hash = "#/";
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [active]);
}
