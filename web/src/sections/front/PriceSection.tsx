import type { Fuel } from "../../api/fuel";
import type { Prices } from "../../api/prices";
import { PriceCard } from "../../components/PriceCard";
import { useFuel } from "../../hooks/useFuel";
import { usePrices } from "../../hooks/usePrices";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  prices: Prices | null;
  fuel: Fuel | null;
  now: Date;
}

function Card({ data }: ViewProps<Data>) {
  return <PriceCard prices={data.prices} fuel={data.fuel} now={data.now} />;
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const prices = usePrices();
    const fuel = useFuel();
    const power = prices !== null && (prices.current !== null || prices.cheapest_window !== null);
    return { data: prices || fuel ? { prices, fuel, now } : null, relevant: power || fuel !== null };
  },
  Mini: Card,
  Medium: Card,
  Full: Card,
});
