import type { EngineLamps, Lamp } from "../../api/engine";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { clock, useLamps } from "./useEngine";

function Lamps({ sources }: { sources: Lamp[] }) {
  return (
    <ul className="engine-lamps" aria-label="Sources">
      {sources.map((l) => (
        <li key={l.name} data-testid={`lamp-${l.name}`} className={`engine-lamp engine-lamp-${l.state}`} title={l.last_ok_at ? `last ok ${clock(l.last_ok_at)}` : "never ok"}>
          {l.name}
        </li>
      ))}
    </ul>
  );
}

const count = (n: number) => `${n} ${n === 1 ? "source" : "sources"}`;

function Mini({ data }: ViewProps<EngineLamps>) {
  const named = (state: Lamp["state"]) => data.sources.filter((l) => l.state === state).map((l) => l.name);
  const groups = [
    { word: "failing", names: named("failing") },
    { word: "out of date", names: named("stale") },
  ].filter((g) => g.names.length > 0);
  const first = groups[0];
  const idle = named("idle").length;
  const total = count(data.sources.length);
  return (
    <section className="mini-section" aria-label="Source lamps">
      <h2 className="mini-title">Source lamps</h2>
      {!first && <p className="mini-line">{idle > 0 ? `${total}, ${idle} never tried` : `${total}, all fine`}</p>}
      {groups.map((g) => (
        <p className="mini-line" key={g.word}>
          {count(g.names.length)} {g.word}
        </p>
      ))}
      {first && <p className="mini-line">{cut(first.names.join(", "), 48)}</p>}
    </section>
  );
}

function Medium({ data }: ViewProps<EngineLamps>) {
  return (
    <section aria-label="Sources">
      <h2 className="mini-title">Sources</h2>
      <Lamps sources={data.sources} />
    </section>
  );
}

export default defineSection<EngineLamps>({
  use: () => {
    const data = useLamps();
    return { data, relevant: !!data && data.sources.length > 0 };
  },
  Mini,
  Medium,
  Full: ({ data }) => <Lamps sources={data.sources} />,
});
