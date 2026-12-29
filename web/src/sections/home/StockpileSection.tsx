import type { Stockpile } from "../../api/stockpile";
import { StockpileLine } from "../../components/StockpileLine";
import { useStockpile } from "../../hooks/useStockpile";
import { defineSection, type ViewProps } from "../types";
import { useCopies } from "./copies";
import { some } from "./text";

interface Data {
  stockpile: Stockpile;
  add: () => Promise<void>;
  undo: () => Promise<void>;
}

function Card({ data }: ViewProps<Data>) {
  return <StockpileLine stockpile={data.stockpile} onAdd={data.add} onUndo={data.undo} />;
}

function Mini({ data: { stockpile } }: ViewProps<Data>) {
  const { offer, added } = stockpile;
  const films = offer ? offer.films : added;
  return (
    <section className="mini-section" aria-label="Rainy-day stockpile">
      <h2 className="mini-title">Stockpile</h2>
      <p className="mini-line">
        {offer
          ? `${films.length} ${films.length === 1 ? "film" : "films"} offered, ${Math.round(offer.total_gb)} GB`
          : "Added to the shelf"}
      </p>
      <p className="mini-line">
        {some(
          films.map((f) => f.title),
          2,
        )}
      </p>
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const { stockpile, add, undo, refetch } = useStockpile();
    const tellCopies = useCopies("stockpile", refetch);
    return {
      data: stockpile && {
        stockpile,
        add: () => add().then(tellCopies),
        undo: () => undo().then(tellCopies),
      },
      relevant: !!stockpile && (stockpile.offer !== null || stockpile.added.length > 0),
    };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
