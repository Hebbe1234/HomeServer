import { formatClock } from "../format";

export function HubBanner({ lastGoodAt }: { lastGoodAt: Date | null }) {
  return (
    <div className="banner" role="alert">
      <strong>Can't reach the hub</strong>
      {lastGoodAt && (
        <>
          {" · "}
          <span>last updated {formatClock(lastGoodAt)}</span>
        </>
      )}
    </div>
  );
}
