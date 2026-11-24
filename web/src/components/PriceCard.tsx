import { useRef, useState } from "react";

import type { Fuel } from "../api/fuel";
import type { Prices } from "../api/prices";
import { FuelNote } from "./FuelNote";
import { PriceNote } from "./PriceNote";

interface Props {
  prices: Prices | null;
  fuel: Fuel | null;
  now: Date;
}

/** Petrol (first) and electricity prices as two slides: swipe sideways, or press a dot. */
export function PriceCard({ prices, fuel, now }: Props) {
  const track = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState(0);
  const slides = [
    fuel && { name: "Petrol", node: <FuelNote fuel={fuel} now={now} /> },
    prices && { name: "Electricity", node: <PriceNote prices={prices} isToday now={now} /> },
  ].filter((slide) => slide !== null && slide !== undefined);
  if (slides.length === 0) return null;

  const onScroll = () => {
    const el = track.current;
    if (el && el.clientWidth > 0) setActive(Math.round(el.scrollLeft / el.clientWidth));
  };
  const show = (index: number) => {
    const el = track.current;
    setActive(index);
    el?.scrollTo?.({ left: index * el.clientWidth, behavior: "smooth" });
  };

  return (
    <div className="pcard">
      <div className="pcard-track" ref={track} onScroll={onScroll} data-testid="price-track">
        {slides.map((slide) => (
          <div className="pcard-slide" key={slide.name}>
            {slide.node}
          </div>
        ))}
      </div>
      {slides.length > 1 && (
        <div className="pcard-dots" role="tablist" aria-label="Prices">
          {slides.map((slide, index) => (
            <button
              key={slide.name}
              type="button"
              role="tab"
              aria-selected={index === active}
              aria-label={slide.name}
              className="pcard-dot"
              onClick={() => show(index)}
            />
          ))}
        </div>
      )}
    </div>
  );
}
