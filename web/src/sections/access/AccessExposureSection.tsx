import { useId } from "react";

import type { WeekExposure } from "../../api/access";
import { usePolled } from "../../hooks/usePolled";
import { defineSection, type ViewProps } from "../types";
import { MEDIUM_ROWS, MoreLink, SignIn, useRelevant } from "./common";
import { ACCESS_POLL_MS, type Answer, exposureRequest } from "./requests";

const ID = "access-exposure";
const TITLE = "Exposure";

type Data = Answer<WeekExposure>;

function List({ data, limit }: { data: Data; limit?: number }) {
  const heading = useId();
  if (data.signin) return <SignIn title={TITLE} />;
  const { week_start, tokens } = data.value;
  // A short list must not leave out a jump.
  const ordered = limit === undefined ? tokens : [...tokens].sort((a, b) => Number(b.spike) - Number(a.spike));
  const shown = ordered.slice(0, limit);
  return (
    <section aria-labelledby={heading}>
      <h2 id={heading}>{TITLE}</h2>
      <p className="adm-sub">
        Reads per client and sensitivity since {week_start}. A level is flagged when this week is more than 5 times that
        client&apos;s own weekly average over the four weeks before.
      </p>
      {tokens.length === 0 ? (
        <p className="adm-sub">No reads this week.</p>
      ) : (
        <ul className="adm-list">
          {shown.map((t) => (
            <li key={t.token}>
              <strong>{t.token}</strong>
              {t.spike && (
                <>
                  {" "}
                  · <em>jump over 5x</em>
                </>
              )}
              <span className="adm-sub">
                {" "}
                ·{" "}
                {t.levels.map((l, i) => (
                  <span key={l.sensitivity}>
                    {i > 0 ? ", " : ""}
                    {l.sensitivity} {l.calls}
                    {l.spike ? " (jump)" : ""}
                  </span>
                ))}
              </span>
            </li>
          ))}
        </ul>
      )}
      <MoreLink id={ID} count={tokens.length - shown.length} />
    </section>
  );
}

function Full({ data }: ViewProps<Data>) {
  return <List data={data} />;
}

function Medium({ data }: ViewProps<Data>) {
  return <List data={data} limit={MEDIUM_ROWS} />;
}

function Mini({ data }: ViewProps<Data>) {
  if (data.signin) return <SignIn title={TITLE} />;
  const count = data.value.tokens.length;
  const jumps = data.value.tokens.flatMap((t) => t.levels).filter((l) => l.spike).length;
  return (
    <section className="mini-section" aria-label={TITLE}>
      <h2 className="mini-title">{TITLE}</h2>
      <p className="mini-line">
        {count === 0 ? "No reads this week" : count === 1 ? "1 client read this week" : `${count} clients read this week`}
      </p>
      {count > 0 && (
        <p className="mini-line">{jumps === 0 ? "No jumps" : jumps === 1 ? "1 jump over 5x" : `${jumps} jumps over 5x`}</p>
      )}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const data = usePolled(exposureRequest.load, ACCESS_POLL_MS);
    const relevant = useRelevant(data?.signin === true);
    return { data, relevant: data !== null && relevant };
  },
  Mini,
  Medium,
  Full,
});
