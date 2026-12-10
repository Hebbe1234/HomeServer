import type { Pocket } from "../api/pocket";
import { inPocketWindow } from "../pocket";

interface Props {
  pocket: Pocket | null;
  now: Date;
}

/** "Take with you": what to carry out of the door, from `show_from` until departure; nothing when empty. */
export function PocketCard({ pocket, now }: Props) {
  if (pocket === null || !inPocketWindow(pocket, now)) return null;
  return (
    <section className="pocket" aria-label="Take with you">
      <h2 className="pocket-title">Take with you</h2>
      <ul className="pocket-list">
        {pocket.items.map((item, i) => (
          <li key={`${item.kind}-${i}`} className={`pocket-item pocket-${item.kind}`}>
            <span className="pocket-text">{item.text}</span>
            <span className="pocket-reason">{item.reason}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
