import { MAX_DAY_OFFSET } from "../format";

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
