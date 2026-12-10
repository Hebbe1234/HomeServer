import { useEffect, useState } from "react";

import { formatAge } from "../age";
import { fetchLine, type LineQuality } from "../api/line";
import { fetchNetworkDevices, patchNetworkDevice, type NetworkDevice } from "../api/network";
import { LineCard } from "../components/LineCard";
import { SourcePage } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

function title(d: NetworkDevice): string {
  return d.name ?? (d.hostname || "Unnamed device");
}

function DeviceRow({
  device,
  now,
  onChange,
}: {
  device: NetworkDevice;
  now: Date;
  onChange: (updated: NetworkDevice) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(device.name ?? "");
  const [failed, setFailed] = useState(false);

  const save = (change: { name?: string | null; known?: boolean }) =>
    patchNetworkDevice(device.mac, change).then(
      (updated) => {
        setFailed(false);
        setEditing(false);
        onChange(updated);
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

function Group({
  heading,
  devices,
  now,
  onChange,
}: {
  heading: string;
  devices: NetworkDevice[];
  now: Date;
  onChange: (d: NetworkDevice) => void;
}) {
  if (devices.length === 0) return null;
  const id = `net-${heading.toLowerCase()}`;
  return (
    <section className="net-section" aria-labelledby={id}>
      <h2 id={id}>
        {heading} ({devices.length})
      </h2>
      <ul className="net-list">
        {devices.map((d) => (
          <DeviceRow key={d.mac} device={d} now={now} onChange={onChange} />
        ))}
      </ul>
    </section>
  );
}

export function NetworkView({
  devices,
  now,
  onChange,
  line = null,
}: {
  devices: NetworkDevice[];
  now: Date;
  onChange: (d: NetworkDevice) => void;
  line?: LineQuality | null;
}) {
  // The hub already sorts unknown first; keep that order inside each group.
  return (
    <SourcePage label="Network" now={now} empty={devices.length === 0} emptyText="No devices seen yet.">
      <LineCard line={line} />
      <Group heading="Online" devices={devices.filter((d) => d.online)} now={now} onChange={onChange} />
      <Group heading="Offline" devices={devices.filter((d) => !d.online)} now={now} onChange={onChange} />
    </SourcePage>
  );
}

export default function NetworkPage() {
  const now = useNow();
  const [devices, setDevices] = useState<NetworkDevice[] | null>(null);
  const [error, setError] = useState(false);
  const [line, setLine] = useState<LineQuality | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchNetworkDevices(controller.signal).then(
      (data) => {
        setDevices(data.devices);
        setError(false);
      },
      () => {
        if (!controller.signal.aborted) setError(true);
      },
    );
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    // The card is optional: a failing or disabled line report just hides it.
    fetchLine(controller.signal).then(setLine, () => undefined);
    return () => controller.abort();
  }, []);

  const replace = (updated: NetworkDevice) =>
    setDevices((list) => list && list.map((d) => (d.mac === updated.mac ? updated : d)));

  if (devices && !error) return <NetworkView devices={devices} now={now} onChange={replace} line={line} />;
  return <SourcePage label="Network" now={now} error={error} empty={false} />;
}
