import { fetchFieldWarnings } from "../../api/fieldWarnings";
import { Fold } from "../../components/Fold";
import { usePolled } from "../../hooks/usePolled";
import { defineSection, type ViewProps } from "../types";
import { MEDIUM_ROWS, MoreLink, PANEL_POLL_MS, names } from "./panelViews";

type Data = string[];

const status = (n: number) => `${n} quiet failure${n === 1 ? "" : "s"}`;

/** "garmin: resting_hr empty ..." names its source before the colon. */
const sourceOf = (warning: string) => warning.split(":")[0]!.trim();

function Mini({ data }: ViewProps<Data>) {
  return (
    <section className="mini-section" aria-label="Quiet failures">
      <h2 className="mini-title">Quiet failures</h2>
      <p className="mini-line">{status(data.length)}</p>
      <p className="mini-line">{names(Array.from(new Set(data.map(sourceOf))))}</p>
    </section>
  );
}

function Medium({ data }: ViewProps<Data>) {
  return (
    <section className="mini-section" aria-label="Quiet failures">
      <h2 className="mini-title">Quiet failures</h2>
      {data.slice(0, MEDIUM_ROWS).map((w) => (
        <p key={w} className="mini-line">
          {w}
        </p>
      ))}
      {data.length > MEDIUM_ROWS && <MoreLink id="field-warnings" label="All quiet failures" />}
    </section>
  );
}

function Full({ data }: ViewProps<Data>) {
  return (
    <Fold title={"Quiet failures"} status={status(data.length)} attention={true}>
      <section className="adm-dead" aria-label="Quiet failures">
        <p className="adm-sub">The source runs, but a field has been mostly empty for days.</p>
        <ul className="net-list">
          {data.map((w) => (
            <li key={w} className="net-item">
              {w}
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}

export default defineSection<Data>({
  use: () => {
    const warnings = usePolled(fetchFieldWarnings, PANEL_POLL_MS);
    return { data: warnings, relevant: warnings !== null && warnings.length > 0 };
  },
  Mini,
  Medium,
  Full,
});
