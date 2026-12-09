import type { SourceName, Today } from "../api/today";
import { formatAge } from "../age";

// The weather has its own note (WeatherNote); these are the sources that feed the timeline.
const NAMES: Array<[SourceName, string]> = [
  ["gcal", "Calendar"],
  ["todoist", "Tasks"],
];

export function SourceNotes({ sources, now }: { sources: Today["sources"]; now: Date }) {
  const notes: string[] = [];
  for (const [name, label] of NAMES) {
    const info = sources[name];
    if (info.muted) continue;
    if (!info.available) notes.push(`${label}: no data yet`);
    else if (info.stale) notes.push(`${label}: ${formatAge(info.as_of ?? "", now)} old`);
  }
  if (notes.length === 0) return null;
  return (
    <ul className="notes">
      {notes.map((text) => (
        <li key={text} className="note note-stale">
          {text}
        </li>
      ))}
    </ul>
  );
}
