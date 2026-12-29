import type { SectionMeta } from "../types";

export const tripsCatalog: SectionMeta[] = [
  {
    id: "trips-head",
    label: "Next trip",
    description: "Name, destination, dates and countdown of the next trip.",
    private: true,
    area: "trips",
    load: () => import("./TripsHeadSection"),
  },
  {
    id: "trips-bookings",
    label: "Trip bookings",
    description: "Flights, hotels and other bookings of a trip, by date.",
    private: true,
    area: "trips",
    load: () => import("./TripsBookingsSection"),
  },
  {
    id: "trips-weather",
    label: "Trip weather",
    description: "The forecast at the destination, day by day.",
    private: true,
    area: "trips",
    load: () => import("./TripsWeatherSection"),
  },
  {
    id: "trips-packing",
    label: "Packing list",
    description: "What to pack for a trip, with ticks.",
    private: true,
    area: "trips",
    load: () => import("./TripsPackingSection"),
  },
  {
    id: "trips-others",
    label: "Other trips",
    description: "The trips after the next one, and the past ones.",
    private: true,
    area: "trips",
    load: () => import("./TripsOthersSection"),
  },
  {
    id: "trips-new",
    label: "New trip",
    description: "Add a trip.",
    private: true,
    area: "trips",
    openLink: false,
    load: () => import("./TripsNewSection"),
  },
];
