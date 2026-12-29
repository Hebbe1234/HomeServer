import { useCallback } from "react";

import { fetchAutopsy, type AutopsyEpic } from "../../api/autopsy";
import { AdminError } from "../../api/admin";
import { Fold } from "../../components/Fold";
import { usePolled } from "../../hooks/usePolled";
import { useAdminToken } from "../adminToken";
import { defineSection, type ViewProps } from "../types";
import { cut } from "../text";
import { MEDIUM_ROWS, MoreLink, PANEL_POLL_MS, names } from "./panelViews";

const ORDER = { unused: 0, too_early: 1, keep: 2 } as const;

function oneLine(e: AutopsyEpic): string {
  const key = e.keys.find((k) => k.label === e.label) ?? e.keys[0];
  return key ? key.reason : "no usage data";
}

const sorted = (rows: AutopsyEpic[]) => [...rows].sort((a, b) => ORDER[a.label] - ORDER[b.label] || a.epic - b.epic);
const status = (rows: AutopsyEpic[]) => {
  const unused = rows.filter((r) => r.label === "unused").length;
  return unused ? `${unused} unused` : `${rows.length} checked`;
};
const titleOf = (e: AutopsyEpic) => `#${e.epic} ${e.title}`;
const verdict = (e: AutopsyEpic) => `${e.label.replace("_", " ")}: ${oneLine(e)}`;

function Mini({ data }: ViewProps<AutopsyEpic[]>) {
  return (
    <section className="mini-section" aria-label="Idea autopsy">
      <h2 className="mini-title">Idea autopsy</h2>
      <p className="mini-line">{status(data)}</p>
      <p className="mini-line">{names(sorted(data).map(titleOf))}</p>
    </section>
  );
}

function Medium({ data }: ViewProps<AutopsyEpic[]>) {
  return (
    <section className="mini-section" aria-label="Idea autopsy">
      <h2 className="mini-title">Idea autopsy</h2>
      <p className="mini-line">{status(data)}</p>
      {sorted(data)
        .slice(0, MEDIUM_ROWS)
        .map((e) => (
          <div key={e.epic} className="mini-line">
            <strong>{cut(titleOf(e), 60)}</strong> <span className="adm-sub">{verdict(e)}</span>
          </div>
        ))}
      <MoreLink id="idea-autopsy" label="All idea autopsy" />
    </section>
  );
}

function Full({ data }: ViewProps<AutopsyEpic[]>) {
  return (
    <Fold title="Idea autopsy" status={status(data)}>
      <section className="adm-dead" aria-label="Idea autopsy">
        <p className="adm-sub">
          Thirty days after an epic shipped: is its card or tool used? Unused only suggests, nothing is removed.
        </p>
        <ul className="net-list">
          {sorted(data).map((e) => (
            <li key={e.epic} className="net-item">
              <strong>
                #{e.epic} {e.title}
              </strong>{" "}
              <span className="adm-sub">
                {verdict(e)}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}

export default defineSection<AutopsyEpic[]>({
  use: () => {
    const { reject } = useAdminToken();
    // A refused token is dropped, so every admin section locks at once (a newer token is not to blame).
    const load = useCallback(
      (signal: AbortSignal) =>
        fetchAutopsy(signal).catch((e: unknown) => {
          if (e instanceof AdminError && e.kind === "rejected-token") reject(e.token);
          throw e;
        }),
      [reject],
    );
    const rows = usePolled(load, PANEL_POLL_MS);
    return { data: rows, relevant: rows !== null && rows.length > 0 };
  },
  Mini,
  Medium,
  Full,
});
