import { formatAge } from "../../age";
import type { DevActivity } from "../../api/devActivity";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { useDevActivity } from "./useDevActivity";

const shown = (n: number | null) => (n === null ? "–" : String(n));

function Numeral({ label, value }: { label: string; value: number | null }) {
  return (
    <div className="dev-num">
      <div className="dev-value">{shown(value)}</div>
      <div className="dev-label">{label}</div>
    </div>
  );
}

function Counts({ data }: { data: DevActivity }) {
  return (
    <section className="dev-nums" aria-label="Counts">
      <Numeral label="Backlog" value={data.backlog} />
      <Numeral label="Ideas" value={data.ideas} />
      <Numeral label="Merged, 24 h" value={data.merged_24h} />
      <Numeral label="Merged, total" value={data.merged_total} />
    </section>
  );
}

function Full({ data }: ViewProps<DevActivity>) {
  const now = useSectionNow();
  return (
    <>
      <Counts data={data} />
      {data.as_of && <p className="source-updated">Updated {formatAge(data.as_of, now)} ago</p>}
      {data.stale && (
        <p className="source-stale" role="status">
          This data is out of date.
        </p>
      )}
    </>
  );
}

export default defineSection<DevActivity>({
  use: () => {
    const data = useDevActivity();
    return { data, relevant: data !== null };
  },
  Mini: ({ data }) => (
    <section className="mini-section" aria-label="Dev counts">
      <h2 className="mini-title">Dev counts</h2>
      <p className="mini-line">Backlog {shown(data.backlog)}</p>
      <p className="mini-line">Merged, 24 h {shown(data.merged_24h)}</p>
      {data.stale && <p className="mini-line quiet-line">Out of date</p>}
    </section>
  ),
  Medium: ({ data }) => (
    <>
      <Counts data={data} />
      {data.stale && <p className="quiet-line">Out of date</p>}
    </>
  ),
  Full,
});
