import type { EngineEvent } from "../../api/engine";
import { ENGINE_HREF } from "../../route";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { clock, useFeed, type Feed } from "./useEngine";

const MEDIUM_ROWS = 8;

function Rows({ events, fresh }: { events: EngineEvent[]; fresh: ReadonlySet<string> }) {
  return (
    <ol className="engine-feed" aria-label="What the hub did lately">
      {events.map((e) => (
        <li key={e.id} className={["engine-row", fresh.has(e.id) ? "engine-row-new" : "", e.ok ? "" : "engine-row-bad"].join(" ").trim()}>
          <span className="engine-time">{clock(e.at)}</span> <span className="engine-label">{e.label}</span>
          {e.detail && <span className="engine-detail"> {e.detail}</span>}
        </li>
      ))}
    </ol>
  );
}

/** "14:02 fuel: run: 3 records" */
const line = (e: EngineEvent) => cut(`${clock(e.at)} ${e.label}${e.detail ? `: ${e.detail}` : ""}`, 56);

function Mini({ data }: ViewProps<Feed>) {
  return (
    <section className="mini-section" aria-label="Engine feed">
      <h2 className="mini-title">Engine feed</h2>
      {data.events.slice(0, 2).map((e) => (
        <p className="mini-line" key={e.id}>
          {line(e)}
        </p>
      ))}
    </section>
  );
}

function Medium({ data }: ViewProps<Feed>) {
  return (
    <section aria-label="Engine room">
      <h2 className="mini-title">Engine room</h2>
      <Rows events={data.events.slice(0, MEDIUM_ROWS)} fresh={data.fresh} />
      <p>
        <a href={ENGINE_HREF}>All in the engine room</a>
      </p>
    </section>
  );
}

function Full({ data }: ViewProps<Feed>) {
  return <Rows events={data.events} fresh={data.fresh} />;
}

export default defineSection<Feed>({
  use: () => {
    const data = useFeed();
    return { data, relevant: !!data && data.events.length > 0 };
  },
  Mini,
  Medium,
  Full,
});
