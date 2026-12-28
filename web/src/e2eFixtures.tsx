import { SourcePage } from "./components/SourcePage";
import { registerSourcePage } from "./pages/registry";

/** One fake source page for the browser tests; only built in with `VITE_E2E_FIXTURES=1`. */
export function registerE2eFixtures(): void {
  registerSourcePage({
    id: "fixture",
    label: "Fixture",
    Page: () => (
      <SourcePage label="Fixture" now={new Date()}>
        <p>Fixture page content</p>
      </SourcePage>
    ),
  });
}

/** What's on events for the browser tests (synthetic), relative to Thursday 26 Nov 2026. */
export const WHATS_ON_FIXTURE = {
  as_of: "2026-11-26T08:00:00Z",
  stale: false,
  events: [
    { kind: "concert", title: "Example Band", venue: "Venue One", start: "2026-11-26T20:00:00+01:00", end: null, url: "https://venue.example/band", language: null, three_d: null, price: 280, seen: false },
    { kind: "film", title: "Example Film", venue: "Cinema A", start: "2026-11-27T18:00:00+01:00", end: null, url: "https://cinema-a.example/1", language: "Danish", three_d: false, price: null, seen: true },
    { kind: "film", title: "Example Film", venue: "Cinema A", start: "2026-11-27T21:00:00+01:00", end: null, url: "https://cinema-a.example/2", language: null, three_d: true, price: null, seen: true },
    { kind: "film", title: "Example Film", venue: "Cinema B", start: "2026-11-27T19:30:00+01:00", end: null, url: "https://cinema-b.example/1", language: null, three_d: null, price: null, seen: true },
    { kind: "film", title: "Another Film", venue: "Cinema B", start: "2026-11-27T20:15:00+01:00", end: null, url: "https://cinema-b.example/2", language: null, three_d: null, price: null, free: false, seen: false },
    { kind: "theatre", title: "Example Play", venue: "Theatre One", start: "2026-11-28T19:30:00+01:00", end: null, url: "https://theatre.example/play", language: null, three_d: null, price: null, free: false, seen: false },
    { kind: "exhibition", title: "Example Exhibition", venue: "Museum", start: "2026-11-29T11:00:00+01:00", end: null, url: null, language: null, three_d: null, price: null, free: false, seen: false },
    { kind: "concert", title: "Another Artist", venue: "Venue One", start: "2026-12-01T19:30:00+01:00", end: null, url: "https://venue.example/artist", language: null, three_d: null, price: null, free: false, seen: false },
    { kind: "concert", title: "Later Orchestra", venue: "Venue One", start: "2027-01-08T19:00:00+01:00", end: null, url: "https://venue.example/later", language: null, three_d: null, price: null, free: false, seen: false },
  ],
};
