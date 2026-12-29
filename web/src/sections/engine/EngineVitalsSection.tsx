import type { EngineLamps } from "../../api/engine";
import { defineSection, type ViewProps } from "../types";
import { clock, useLamps } from "./useEngine";

function parts(data: EngineLamps): string[] {
  const v = data.vitals;
  if (!v) return [];
  return [
    v.disk_free_gb !== null && `${v.disk_free_gb} GB free`,
    v.mem_used_pct !== null && `memory ${v.mem_used_pct}%`,
    v.load1 !== null && `load ${v.load1}`,
  ].filter((p): p is string => !!p);
}

const next = (run: { source: string; at: string }) => `Next run: ${run.source} at ${clock(run.at)}`;

function Full({ data }: ViewProps<EngineLamps>) {
  const vitals = parts(data);
  return (
    <>
      {vitals.length > 0 && <p className="engine-vitals">{vitals.join(" · ")}</p>}
      {data.next_run && <p className="engine-next">{next(data.next_run)}</p>}
    </>
  );
}

function Mini({ data }: ViewProps<EngineLamps>) {
  const [first, ...rest] = parts(data);
  return (
    <section className="mini-section" aria-label="Box vitals">
      <h2 className="mini-title">Box vitals</h2>
      {first && <p className="mini-line">{first}</p>}
      {rest.length > 0 && <p className="mini-line">{rest.join(", ")}</p>}
      {data.next_run && <p className="mini-line">{next(data.next_run)}</p>}
    </section>
  );
}

function Medium(props: ViewProps<EngineLamps>) {
  return (
    <section aria-label="Box vitals">
      <h2 className="mini-title">Box vitals</h2>
      <Full {...props} />
    </section>
  );
}

export default defineSection<EngineLamps>({
  use: () => {
    const data = useLamps();
    return { data, relevant: !!data && (parts(data).length > 0 || data.next_run !== null) };
  },
  Mini,
  Medium,
  Full,
});
