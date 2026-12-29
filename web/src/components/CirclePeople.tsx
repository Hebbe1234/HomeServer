import { useState } from "react";

import { PersonLink } from "./PersonLink";
import { Fold } from "./Fold";
import {
  addCirclePerson,
  deleteCirclePerson,
  patchCirclePerson,
  type CircleEntry,
  type CirclePerson,
} from "../api/circlePeople";
import { circleDetail, circleStatus, circleStore } from "../sections/admin/panelData";
import { once } from "../sections/admin/panelStore";
import { useCopies } from "../sections/home/copies";

const splitList = (text: string) =>
  text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

const nothing = () => {};

/** A field that follows the hub, except while it holds something the owner typed and has not saved. */
function useSynced(server: string) {
  const [state, setState] = useState({ seen: server, text: server, typed: false });
  if (state.seen !== server) {
    const follow = !state.typed || state.text === state.seen;
    setState({ seen: server, text: follow ? server : state.text, typed: !follow });
  }
  const type = (text: string) => setState((old) => ({ ...old, text, typed: true }));
  /** Call once `sent` is saved; anything typed since stays. */
  const saved = (sent: string) => setState((old) => (old.text === sent ? { ...old, typed: false } : old));
  return [state.text, type, saved] as const;
}

function Row({
  name,
  detail,
  person,
  entry,
  run,
}: {
  name: string;
  detail: string;
  person: CirclePerson | undefined;
  entry: CircleEntry | undefined;
  run: (key: string, action: () => Promise<void>, saved?: () => void) => void;
}) {
  const [aliases, setAliases, aliasesSaved] = useSynced(person?.aliases.join(", ") ?? "");
  const [gap, setGap, gapSaved] = useSynced(person?.target_gap_days?.toString() ?? "");
  const muted = person?.muted ?? false;

  // Birthday people get a settings row on first change; people who already have one are patched.
  const change = (
    patch: {
      aliases?: string[];
      muted?: boolean;
      target_gap_days?: number | null;
    },
    saved?: () => void,
  ) =>
    run(
      `circle:${name}:${JSON.stringify(patch)}`,
      () =>
        person
          ? patchCirclePerson(person.id, patch)
          : addCirclePerson({
              name,
              birthday_id: entry?.birthday_id ?? null,
              ...patch,
            }),
      saved,
    );
  const saveGap = () => {
    const days = gap.trim() === "" ? null : Number(gap);
    if (days !== null && !Number.isInteger(days)) {
      run(`circle:${name}:gap`, () =>
        Promise.reject(new Error("Target gap must be a whole number of days")),
      );
      return;
    }
    change({ target_gap_days: days }, () => gapSaved(gap));
  };

  return (
    <li className="net-item">
      <strong>
        <PersonLink name={name} />
      </strong> <span className="adm-sub">{detail}</span>
      <div className="net-edit">
        <input
          className="net-input"
          aria-label={`Aliases for ${name}`}
          placeholder="Aliases, comma separated"
          value={aliases}
          onChange={(e) => setAliases(e.target.value)}
        />
        <button
          className="adm-btn"
          type="button"
          onClick={() => change({ aliases: splitList(aliases) }, () => aliasesSaved(aliases))}
        >
          Save aliases
        </button>
        <input
          className="net-input"
          aria-label={`Target gap in days for ${name}`}
          placeholder="Target gap (days)"
          inputMode="numeric"
          value={gap}
          onChange={(e) => setGap(e.target.value)}
        />
        <button className="adm-btn" type="button" onClick={saveGap}>
          Save gap
        </button>
      </div>
      <div className="net-actions">
        <button
          className="adm-btn"
          type="button"
          aria-pressed={muted}
          onClick={() => change({ muted: !muted })}
        >
          {muted ? `Unmute ${name}` : `Mute ${name}`}
        </button>
        {person && (
          <button
            className="adm-btn"
            type="button"
            onClick={() => run(`circle:delete:${person.id}`, () => deleteCirclePerson(person.id))}
          >
            {person.birthday_id === null ? `Remove ${name}` : `Reset ${name}`}
          </button>
        )}
      </div>
    </li>
  );
}

/** Admin section "Circle": who is tracked, with mute, aliases, target gap and extra people. */
export default function CirclePeople() {
  const data = circleStore.useData();
  const changed = useCopies("circle", nothing); // the Circle line on Me asks again
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [newAliases, setNewAliases] = useState("");

  if (!data) return null; // not available (old hub): the section stays hidden

  const run = (key: string, action: () => Promise<void>, saved?: () => void) => {
    void once(key, () =>
      action().then(
        () => {
          saved?.();
          setError(null);
          changed();
          return circleStore.refresh().catch(() => {});
        },
        (e: unknown) => setError(e instanceof Error ? e.message : "Could not save"),
      ),
    );
  };
  const add = () => {
    const trimmed = name.trim();
    if (!trimmed) return;
    run(`circle:add:${trimmed}`, async () => {
      await addCirclePerson({ name: trimmed, aliases: splitList(newAliases) });
      setName("");
      setNewAliases("");
    });
  };

  const byId = new Map(data.people.map((p) => [p.id, p]));
  const shownIds = new Set<number>();
  const rows = data.entries.map((e) => {
    const person = e.person_id === null ? undefined : byId.get(e.person_id);
    if (person) shownIds.add(person.id);
    return (
      <Row
        key={`e:${e.name}`}
        name={e.name}
        detail={circleDetail(e)}
        person={person}
        entry={e}
        run={run}
      />
    );
  });
  // Muted people and people added without enough meetings yet have a row but no stats.
  const others = data.people
    .filter((p) => !shownIds.has(p.id))
    .map((p) => (
      <Row
        key={`p:${p.id}`}
        name={p.name}
        detail={
          p.muted
            ? "muted"
            : "needs at least 3 meetings with this name or alias"
        }
        person={p}
        entry={undefined}
        run={run}
      />
    ));

  return (
    <Fold
      title={"Circle"}
      status={circleStatus(data)}
      attention={false}
    >
      <section className="adm-dead" aria-label="Circle">
        <p className="adm-sub">
          People you meet, found from calendar titles. Birthday people are
          included automatically. Muting hides a person from the overdue list,
          the weekly review and the Sunday line.
        </p>
        {error && (
          <p className="net-error" role="alert">
            {error}
          </p>
        )}
        <ul className="net-list">
          {rows}
          {others}
        </ul>
        {rows.length + others.length === 0 && (
          <p className="adm-sub">Nobody has three meetings yet.</p>
        )}
        <div className="adm-add">
          <input
            className="net-input"
            aria-label="New person"
            placeholder="Name (not in birthdays)"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <input
            className="net-input"
            aria-label="New person aliases"
            placeholder="Aliases, comma separated"
            value={newAliases}
            onChange={(e) => setNewAliases(e.target.value)}
          />
          <button className="adm-btn" type="button" onClick={add}>
            Add person
          </button>
        </div>
      </section>
    </Fold>
  );
}
