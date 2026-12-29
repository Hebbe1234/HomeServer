import { defineSection, type ViewProps } from "../types";
import { DeviceList, deviceName } from "./DeviceList";
import { useDevices, type Devices } from "./useNetwork";

function Full({ data }: ViewProps<Devices>) {
  return <DeviceList heading="Offline" devices={data.devices.filter((d) => !d.online)} onChanged={data.changed} />;
}

function Mini({ data }: ViewProps<Devices>) {
  const offline = data.devices.filter((d) => !d.online);
  const first = offline[0];
  return (
    <section className="mini-section" aria-label="Devices offline">
      <h2 className="mini-title">Devices offline</h2>
      <p className="mini-line">{offline.length} offline</p>
      {first && <p className="mini-line">{deviceName(first)} is gone from the network</p>}
    </section>
  );
}

export default defineSection<Devices>({
  use: () => {
    const devices = useDevices();
    return { data: devices, relevant: devices !== null && devices.devices.some((d) => !d.online) };
  },
  Mini,
  Medium: Full,
  Full,
});
