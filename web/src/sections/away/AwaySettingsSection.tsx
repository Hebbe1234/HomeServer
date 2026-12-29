import { HICCUPS, newKey, setHidden, SHIPPED } from "../../api/nightShiftPrefs";
import { listSourcePages } from "../../pages/registry";
import { AWAY_HREF } from "../../route";
import { defineSection, type ViewProps } from "../types";
import { useHidden } from "./useHidden";

interface Data {
  hidden: Set<string>;
}

function Toggle({ id, label, hint, hidden }: Data & { id: string; label: string; hint?: string }) {
  return (
    <li className="adm-row">
      <label>
        <input type="checkbox" checked={!hidden.has(id)} onChange={(e) => setHidden(id, !e.target.checked)} /> {label}
        {hint && <span className="adm-sub"> {hint}</span>}
      </label>
    </li>
  );
}

function Groups({ hidden }: Data) {
  return (
    <ul className="adm-list">
      <Toggle hidden={hidden} id={SHIPPED} label="Shipped work" hint="merged PRs and closed issues" />
      <Toggle hidden={hidden} id={HICCUPS} label="Hiccups" hint="sources that failed or recovered" />
    </ul>
  );
}

function Mini({ data: { hidden } }: ViewProps<Data>) {
  const ids = [SHIPPED, HICCUPS, ...listSourcePages().map((s) => newKey(s.id))];
  const off = ids.filter((id) => hidden.has(id)).length;
  return (
    <section className="mini-section" aria-label="While you were away settings">
      <h2 className="mini-title">While you were away</h2>
      <p className="mini-line">{off === 0 ? "Everything is shown" : `${off} ${off === 1 ? "group" : "groups"} hidden`}</p>
      <p className="mini-line">
        <a href={AWAY_HREF}>Choose what to show</a>
      </p>
    </section>
  );
}

function Medium({ data }: ViewProps<Data>) {
  return (
    <section className="adm" aria-label="While you were away settings">
      <h2 className="mini-title">What to show</h2>
      <Groups hidden={data.hidden} />
      <p>
        <a href={AWAY_HREF}>Choose sources</a>
      </p>
    </section>
  );
}

function Full({ data: { hidden } }: ViewProps<Data>) {
  return (
    <section className="adm" aria-label="While you were away settings">
      <p className="adm-sub">Choose what the line on the Day screen and its details page may tell you. Saved in this browser.</p>
      <Groups hidden={hidden} />
      <h2 className="source-title">New records</h2>
      <ul className="adm-list">
        {listSourcePages().map((s) => (
          <Toggle hidden={hidden} key={s.id} id={newKey(s.id)} label={s.label} />
        ))}
      </ul>
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const hidden = useHidden();
    return { data: { hidden }, relevant: true };
  },
  Mini,
  Medium,
  Full,
});
