import { useId, useState } from "react";

import { formatAge } from "../../age";
import { patchNetworkDevice, type NetworkDevice } from "../../api/network";
import { useSectionNow } from "../PageData";

function title(d: NetworkDevice): string {
  return d.name ?? (d.hostname || "Unnamed device");
}

function DeviceRow({ device, now, onChanged }: { device: NetworkDevice; now: Date; onChanged: () => void }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(device.name ?? "");
  const [failed, setFailed] = useState(false);

  const save = (change: { name?: string | null; known?: boolean }) =>
    patchNetworkDevice(device.mac, change).then(
      () => {
        setFailed(false);
        setEditing(false);
        onChanged();
      },
      () => setFailed(true),
    );

  return (
    <li className="net-item" data-known={device.known ? "true" : "false"}>
      <h3 className="net-name">
        {title(device)}
        {!device.known && <span className="net-tag">Unknown</span>}
      </h3>
      <p>
        {[device.ip, device.mac, device.vendor, device.online ? "online" : `seen ${formatAge(device.last_seen, now)} ago`]
          .filter(Boolean)
          .join(", ")}
      </p>
      {editing ? (
        <form
          className="net-edit"
          onSubmit={(e) => {
            e.preventDefault();
            void save({ name: draft.trim() || null });
          }}
        >
          <input
            className="net-input"
            aria-label={`Name for ${title(device)}`}
            value={draft}
            maxLength={100}
            onChange={(e) => setDraft(e.target.value)}
          />
          <button type="submit" className="ip-chip">
            Save
          </button>
          <button type="button" className="ip-chip" onClick={() => setEditing(false)}>
            Cancel
          </button>
        </form>
      ) : (
        <div className="net-actions">
          <button type="button" className="ip-chip" onClick={() => setEditing(true)}>
            Rename
          </button>
          <button type="button" className="ip-chip" onClick={() => void save({ known: !device.known })}>
            {device.known ? "Mark unknown" : "Mark known"}
          </button>
        </div>
      )}
      {failed && (
        <p className="net-error" role="alert">
          Could not save, try again.
        </p>
      )}
    </li>
  );
}

/** One group of devices under its heading, as the Network page always drew them. */
export function DeviceList({
  heading,
  devices,
  onChanged,
}: {
  heading: string;
  devices: NetworkDevice[];
  onChanged: () => void;
}) {
  const id = useId();
  const now = useSectionNow();
  return (
    <section className="net-section" aria-labelledby={id}>
      <h2 id={id}>
        {heading} ({devices.length})
      </h2>
      <ul className="net-list">
        {devices.map((d) => (
          <DeviceRow key={d.mac} device={d} now={now} onChanged={onChanged} />
        ))}
      </ul>
    </section>
  );
}

export const deviceName = title;
