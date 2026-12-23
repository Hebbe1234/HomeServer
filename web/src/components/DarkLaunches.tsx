import { useEffect, useState } from "react";

import { fetchDarkLaunches, type DarkLaunches as Data } from "../api/darkLaunches";

const ISSUES_URL = "https://github.com/Hebbe1234/HomeServer/issues";

function age(days: number): string {
  return days === 1 ? "1 day" : `${days} days`;
}

/** "Built, not running": features merged but waiting for a setting. Hidden when there are none. */
export default function DarkLaunches() {
  const [data, setData] = useState<Data | null>(null);

  useEffect(() => {
    const c = new AbortController();
    fetchDarkLaunches(c.signal).then(setData, () => {
      // Not available (old hub): the section stays hidden.
    });
    return () => c.abort();
  }, []);

  if (!data || data.entries.length === 0) return null;
  return (
    <section className="dark-launches" aria-label="Built, not running">
      <h2 className="sources-heading">Built, not running</h2>
      <p>{data.total}</p>
      <ul className="dark-launches-list">
        {data.entries.map((e) => (
          <li key={e.name}>
            <strong>{e.name}</strong>, dark {age(e.dark_days)}
            {e.regressed && " (was on, now off)"}
            {e.issue !== null && (
              <>
                {" "}
                <a href={`${ISSUES_URL}/${e.issue}`} target="_blank" rel="noreferrer">
                  #{e.issue}
                </a>
              </>
            )}
            <span className="dark-launches-sub">
              Missing: {e.missing.join(", ")}. {e.owner_step}
            </span>
          </li>
        ))}
      </ul>
      {data.parked > 0 && <p className="dark-launches-sub">{data.parked} parked on purpose</p>}
    </section>
  );
}
