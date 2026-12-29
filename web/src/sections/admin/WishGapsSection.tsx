import { formatAge } from "../../age";
import { fetchWishLog, type WishLog } from "../../api/wishLog";
import { Fold } from "../../components/Fold";
import { usePolled } from "../../hooks/usePolled";
import { defineSection, type ViewProps } from "../types";
import { MEDIUM_ROWS, MoreLink, PANEL_POLL_MS, names } from "./panelViews";

interface Row {
  key: string;
  name: string;
  detail: string;
}

const status = (n: number) => `${n} asked but missing`;

/** The gaps first, then the tools that answer but are never useful. */
function rowsOf(log: WishLog, now: Date): Row[] {
  return [
    ...log.gaps.map((g) => ({
      key: `${g.kind}:${g.name}`,
      name: g.kind === "search" ? `search "${g.name}"` : g.name,
      detail: `${g.gaps} gaps, last seen ${formatAge(g.last_seen, now)} ago`,
    })),
    ...log.silently_broken.map((b) => ({
      key: `broken:${b.name}`,
      name: b.name,
      detail: `silently broken: never useful in ${b.calls} calls`,
    })),
  ];
}

function Mini({ data }: ViewProps<WishLog>) {
  const rows = rowsOf(data, new Date());
  return (
    <section className="mini-section" aria-label="Asked but missing">
      <h2 className="mini-title">Asked but missing</h2>
      <p className="mini-line">{status(rows.length)}</p>
      <p className="mini-line">{names(rows.map((r) => r.name))}</p>
    </section>
  );
}

function Medium({ data }: ViewProps<WishLog>) {
  const rows = rowsOf(data, new Date());
  // The broken tools come last: say how many there are when some of them are cut off.
  const broken = data.silently_broken.length;
  const cutOff = broken > 0 && rows.length > MEDIUM_ROWS;
  return (
    <section className="mini-section" aria-label="Asked but missing">
      <h2 className="mini-title">Asked but missing</h2>
      <p className="mini-line">
        {status(rows.length)}
        {cutOff ? `, ${broken} silently broken` : ""}
      </p>
      {rows.slice(0, MEDIUM_ROWS).map((r) => (
        <div key={r.key} className="mini-line">
          <strong>{r.name}</strong> <span className="adm-sub">{r.detail}</span>
        </div>
      ))}
      <MoreLink id="wish-gaps" label="All asked but missing" />
    </section>
  );
}

function Full({ data }: ViewProps<WishLog>) {
  const rows = rowsOf(data, new Date());
  return (
    <Fold title={"Asked but missing"} status={status(rows.length)} attention={true}>
      <section className="adm-dead" aria-label="Asked but missing">
        <p className="adm-sub">What was asked of the hub in the last {data.window_days} days that it could not give.</p>
        <ul className="net-list">
          {rows.map((r) => (
            <li key={r.key} className="net-item">
              <strong>{r.name}</strong> <span className="adm-sub">{r.detail}</span>
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}

export default defineSection<WishLog>({
  use: () => {
    const log = usePolled(fetchWishLog, PANEL_POLL_MS);
    const count = log ? log.gaps.length + log.silently_broken.length : 0;
    return { data: log, relevant: count > 0 };
  },
  Mini,
  Medium,
  Full,
});
