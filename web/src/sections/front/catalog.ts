import type { SectionMeta } from "../types";

export const frontCatalog: SectionMeta[] = [
  { id: "clock", label: "Clock and date", description: "The time and today's date.", private: false, area: "front:side", today: true, openLink: false, load: () => import("./ClockSection") },
  { id: "weather", label: "Weather", description: "The weather right now.", private: false, area: "front:side", today: true, openLink: false, load: () => import("./WeatherSection") },
  { id: "price", label: "Prices", description: "Petrol and electricity prices.", private: false, area: "front:side", openLink: false, load: () => import("./PriceSection") },
  { id: "library", label: "Library", description: "Loans, due dates and reservations.", private: false, area: "front:side", load: () => import("./LibrarySection") },
  { id: "parcels", label: "Parcels", description: "Parcels that are on their way.", private: true, area: "front:side", load: () => import("./ParcelsSection") },
  { id: "trip", label: "Trip countdown", description: "Countdown to the next trip and how much is packed.", private: true, area: "front:side", load: () => import("./TripSection") },
  { id: "checkin", label: "Check-in", description: "Today's mood and energy.", private: true, area: "front:side", today: true, load: () => import("./CheckinSection") },
  { id: "standing-orders", label: "Standing orders", description: "A warning when a promise is not armed.", private: false, openLink: false, area: "front:main", load: () => import("./StandingOrdersSection") },
  { id: "search", label: "Search", description: "Search everything in the hub.", private: true, area: "front:main", load: () => import("./SearchSection") },
  { id: "brief", label: "Daily brief", description: "The morning summary of the day.", private: true, area: "front:main", frame: "brief-slot", load: () => import("./BriefSection") },
  { id: "attention", label: "Attention", description: "The most urgent thing right now.", private: false, area: "front:main", load: () => import("./AttentionSection") },
  { id: "fresh-start", label: "Fresh start", description: "Restart or drop a lapsed goal or rhythm.", private: true, area: "front:main", load: () => import("./FreshStartSection") },
  { id: "guest-chip", label: "Guest mode", description: "Turn guest mode on or off.", private: false, area: "front:main", load: () => import("./GuestChipSection") },
  { id: "timeline", label: "Day plan", description: "Events and tasks, day by day.", private: false, area: "front:main", today: true, load: () => import("./TimelineSection") },
  { id: "tomorrow-preview", label: "Tomorrow", description: "The first things tomorrow.", private: true, area: "front:main", today: true, load: () => import("./TomorrowPreviewSection") },
  { id: "page-buttons", label: "Page buttons", description: "Links to your pages.", private: false, area: "front:main", load: () => import("./PageButtonsSection") },
  { id: "sources", label: "Sources", description: "Links to the source pages and their state.", private: true, area: "front:main", load: () => import("./SourcesSection") },
  { id: "admin-links", label: "Admin links", description: "Admin, inbox, backlog and access.", private: true, area: "front:main", load: () => import("./AdminLinksSection") },
  { id: "source-notes", label: "Data age", description: "A note when calendar or task data is old.", private: false, area: "front:main", today: true, load: () => import("./SourceNotesSection") },
  { id: "wish-add", label: "Add a wish", description: "Park something you want to buy.", private: true, area: null, load: () => import("./WishAddSection") },
];
