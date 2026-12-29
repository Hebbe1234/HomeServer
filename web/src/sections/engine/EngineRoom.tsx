import { useNow } from "../../hooks/useNow";
import { LayoutPage } from "../LayoutPage";
import { PageNotice } from "../PageNotice";
import { isNight } from "./poller";
import { feedPoller } from "./useEngine";

function Notice() {
  const { value, failed } = feedPoller.useState();
  return <PageNotice label="Engine room" outcome={{ value, failed: failed && value === null }} />;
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
