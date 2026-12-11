import { useState } from "react";

import { HICCUPS, newKey, readHidden, SHIPPED, setHidden } from "../api/nightShiftPrefs";
import { BackLink } from "../components/SourcePage";
import { listSourcePages } from "./registry";

function Toggle({ id, label, hint }: { id: string; label: string; hint?: string }) {
  const [shown, setShown] = useState(() => !readHidden().has(id));
  return (
    <li className="adm-row">
      <label>
        <input
          type="checkbox"
          checked={shown}
          onChange={(e) => {
            setHidden(id, !e.target.checked);
            setShown(e.target.checked);
          }}
        />{" "}
        {label}
        {hint && <span className="adm-sub"> {hint}</span>}
      </label>
    </li>
  );
}

/** Switch the groups of "While you were away" on and off; the choice is kept in this browser. */
export default function NightShiftSettingsPage() {
  const sources = listSourcePages();
  return (
    <div className="source-page adm">
      <header className="source-head">
        <BackLink />
        <h1 className="source-title">While you were away</h1>
      </header>
      <p className="adm-sub">Choose what the line on the Day screen and its details page may tell you. Saved in this browser.</p>
      <ul className="adm-list">
        <Toggle id={SHIPPED} label="Shipped work" hint="merged PRs and closed issues" />
        <Toggle id={HICCUPS} label="Hiccups" hint="sources that failed or recovered" />
      </ul>
      <h2 className="source-title">New records</h2>
      <ul className="adm-list">
        {sources.map((s) => (
          <Toggle key={s.id} id={newKey(s.id)} label={s.label} />
        ))}
      </ul>
    </div>
  );
}
