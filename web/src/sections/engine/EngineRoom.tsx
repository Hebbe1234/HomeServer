import { useNow } from "../../hooks/useNow";
import { LayoutPage } from "../LayoutPage";
import { PageNotice } from "../PageNotice";
import { outcomeOf } from "../shared";
import { isNight, NIGHT_POLL_MS } from "./poller";
import { feedPoller } from "./useEngine";

function Notice() {
  return <PageNotice label="Engine room" pollMs={NIGHT_POLL_MS} outcome={outcomeOf(feedPoller.useState())} />;
}

/** The engine room: a quiet live feed of what the hub does, a lamp per source and the box vitals. */
export function EngineRoom() {
  const night = isNight(useNow());
  return (
    <LayoutPage
      id="engine"
      title="Engine room"
      className={night ? "engine-page engine-night" : "engine-page"}
      bodyClassName="engine-grid"
      notice={<Notice />}
    />
  );
}
