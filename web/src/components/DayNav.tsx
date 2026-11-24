export const MAX_DAY_OFFSET = 13; // the hub holds data from today to +13 days

interface Props {
  offset: number;
  onChange: (offset: number) => void;
}

export function DayNav({ offset, onChange }: Props) {
  return (
    <nav className="daynav" aria-label="Day navigation">
      <button
        type="button"
        aria-label="Previous day"
        disabled={offset <= 0}
        onClick={() => onChange(offset - 1)}
      >
        ‹
      </button>
      <span className="daynav-label">
        {offset === 0
          ? "Today"
          : offset === 1
            ? "Tomorrow"
            : `In ${offset} days`}
      </span>
      <button
        type="button"
        aria-label="Next day"
        disabled={offset >= MAX_DAY_OFFSET}
        onClick={() => onChange(offset + 1)}
      >
        ›
      </button>
    </nav>
  );
}
