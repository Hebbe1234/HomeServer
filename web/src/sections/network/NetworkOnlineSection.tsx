import { defineSection, type ViewProps } from "../types";
import { DeviceList, deviceName } from "./DeviceList";
import { useDevices, type Devices } from "./useNetwork";

function Full({ data }: ViewProps<Devices>) {
  const online = data.devices.filter((d) => d.online);
  // Nothing at all seen yet: say so here, since the offline list will not.
  if (data.devices.length === 0) return <p className="empty">No devices seen yet.</p>;
  return <DeviceList heading="Online" devices={online} onChanged={data.changed} />;
}

function Mini({ data }: ViewProps<Devices>) {
  const online = data.devices.filter((d) => d.online);
  const unknown = online.filter((d) => !d.known);
  const first = unknown[0];
  return (
    <section className="mini-section" aria-label="Devices online">
      <h2 className="mini-title">Devices online</h2>
      <p className="mini-line">
        {online.length} online{unknown.length > 0 ? `, ${unknown.length} unknown` : ""}
      </p>
      {first && <p className="mini-line">Unknown: {deviceName(first)}</p>}
    </section>
  );
}

export default defineSection<Devices>({
  use: () => {
    const devices = useDevices();
    return {
      data: devices,
      // With devices that are all offline, the offline section has the say.
      relevant: devices !== null && (devices.devices.length === 0 || devices.devices.some((d) => d.online)),
    };
  },
  Mini,
  Medium: Full,
  Full,
});
