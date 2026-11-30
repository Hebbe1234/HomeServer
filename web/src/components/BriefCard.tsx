import { useId, useState } from "react";

import type { Brief, BriefWeather } from "../api/brief";

interface Props {
  brief: Brief | null;
}

function weatherLine(w: BriefWeather): string {
  let line = `${Math.round(w.temperature_c)} °C, ${w.condition}`;
  if (w.high_c !== null && w.low_c !== null)
    line += `, high ${Math.round(w.high_c)} / low ${Math.round(w.low_c)}`;
  if (w.wind_kmh !== null) line += `, wind ${Math.round(w.wind_kmh)} km/h`;
  return line;
}

const HINTS = { umbrella: "Take an umbrella.", warm: "Dress warm." };

/**
 * The daily brief: the lead sentence is always visible, the details open on tap. The lead row has
 * a fixed minimum height that its slot reserves, so loading the brief moves nothing. An answer
 * without `sections` renders from `text` (first line is the lead, the rest the details).
 */
export function BriefCard({ brief }: Props) {
  const [open, setOpen] = useState(false);
  const [listening, setListening] = useState(false);
  const bodyId = useId();
  const lines = brief
    ? brief.text.split("\n").filter((line) => line.trim() !== "")
    : [];
  if (!brief || lines.length === 0) return null;

  const sections = brief.sections;
  const lead = sections?.lead.trim() ? sections.lead : lines[0]!;
  const hasDetails = sections
    ? sections.weather !== null ||
      sections.schedule.length > 0 ||
      sections.heads_up.length > 0
    : lines.length > 1;

  return (
    <section className="brief" aria-label="Daily brief">
      <button
        type="button"
        className="brief-toggle"
        aria-expanded={open}
        aria-controls={bodyId}
        disabled={!hasDetails}
        onClick={() => setOpen(!open)}
      >
        <span className="brief-lead">{lead}</span>
        {hasDetails && (
          <span className="brief-chevron" aria-hidden="true">
            {open ? "Less" : "More"}
          </span>
        )}
      </button>
      {brief.audio_url && (
        <div className="brief-audio">
          {listening ? (
            <audio
              controls
              autoPlay
              preload="none"
              src={brief.audio_url}
              aria-label="Spoken brief"
            />
          ) : (
            <button
              type="button"
              className="brief-listen"
              aria-label="Play spoken brief"
              onClick={() => setListening(true)}
            >
              Listen
            </button>
          )}
        </div>
      )}
      <div id={bodyId} className="brief-body" hidden={!open}>
        {sections ? (
          <>
            {sections.weather && (
              <p className="brief-weather">
                {weatherLine(sections.weather)}
                {sections.weather.hint && (
                  <strong> {HINTS[sections.weather.hint]}</strong>
                )}
              </p>
            )}
            {sections.schedule.length > 0 && (
              <ul className="brief-schedule">
                {sections.schedule.map((entry, index) => (
                  <li key={index}>
                    <span className="brief-time">
                      {entry.time ?? "All day"}
                    </span>
                    <span>
                      {entry.kind === "task"
                        ? `${entry.title} (task)`
                        : entry.title}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {sections.heads_up.map((line, index) => (
              <p key={index} className="brief-headsup">
                {line}
              </p>
            ))}
          </>
        ) : (
          lines.slice(1).map((line, index) => <p key={index}>{line}</p>)
        )}
      </div>
    </section>
  );
}
