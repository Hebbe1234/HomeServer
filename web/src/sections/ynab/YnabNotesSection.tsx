import { fetchInflationLine } from "../../api/inflation";
import { useLumps } from "../../hooks/useLumps";
import { usePolled } from "../../hooks/usePolled";
import { defineSection, type ViewProps } from "../types";

const INFLATION_POLL_MS = 60 * 60_000;

interface Data {
  inflation: string | null;
  lumps: string | null;
}

function Notes({ data }: ViewProps<Data>) {
  return (
    <>
      {data.inflation && (
        <p className="ynab-inflation" aria-label="Personal inflation">
          {data.inflation}
        </p>
      )}
      {data.lumps && (
        <p className="ynab-inflation" aria-label="Lumpy months">
          {data.lumps}
        </p>
      )}
    </>
  );
}

export default defineSection<Data>({
  use: () => {
    const inflation = usePolled(fetchInflationLine, INFLATION_POLL_MS);
    const lumps = useLumps();
    const any = inflation !== null || lumps !== null;
    return { data: any ? { inflation, lumps } : null, relevant: any };
  },
  Mini: ({ data }) => (
    <section className="mini-section" aria-label="Money notes">
      <h2 className="mini-title">Money notes</h2>
      {/* The first fact of each sentence: inflation.py adds more after ";", lumps.py after " (". */}
      {data.inflation && <p className="mini-line">{data.inflation.split(/;\s|\.\s/)[0]}</p>}
      {data.lumps && <p className="mini-line">{data.lumps.split(" (")[0]}</p>}
    </section>
  ),
  Medium: Notes,
  Full: Notes,
});
