import { Fold } from "../../components/Fold";
import { sectionHref } from "../../route";
import { useAdminToken } from "../adminToken";
import { defineSection, type ViewProps } from "../types";
import { undo, useIdeas, type IdeasState } from "./ideas";
import { Messages } from "./Messages";

interface Data {
  state: IdeasState;
}

function Full({ data }: ViewProps<Data>) {
  const { forget } = useAdminToken();
  const { last, undoing } = data.state;
  return (
    <>
      <Messages rank={3} />
      <Fold title="Undo and token" status={last ? `last: ${last}` : "nothing to undo"}>
        <div className="adm-bar">
          <button className="adm-btn" type="button" onClick={undo} disabled={last === null || undoing}>
            Undo last
          </button>
          {last && <span className="adm-sub">Last: {last}</span>}
          <button className="adm-btn" type="button" onClick={forget}>
            Forget token
          </button>
        </div>
      </Fold>
    </>
  );
}

export default defineSection<Data>({
  use: () => ({ data: { state: useIdeas({ watch: false }) }, relevant: true }),
  Mini: ({ data }) => (
    <section className="mini-section" aria-label="Undo and token">
      <h2 className="mini-title">Admin</h2>
      <p className="mini-line">{data.state.last ? `Last: ${data.state.last}` : "Nothing to undo"}</p>
      <p className="mini-line">
        <a href={sectionHref("admin-token")}>Undo and token</a>
      </p>
    </section>
  ),
  Medium: Full,
  Full,
});
