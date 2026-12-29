import { fetchLine, type LineQuality } from "../../api/line";
import { fetchNetworkDevices, type NetworkDevice, type NetworkDevices } from "../../api/network";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useCopies } from "../home/copies";
import { shared } from "../shared";

export const NETWORK_POLL_MS = 60_000; // devices come and go
export const LINE_POLL_MS = 15 * 60_000; // the verdict covers a week

/** The id the device sections share: a rename in one makes every copy load again. */
export const NETWORK_ID = "network-devices";

export const devicesRequest = shared<NetworkDevices>(() => fetchNetworkDevices());

function loadLine(signal: AbortSignal): Promise<LineQuality> {
  return fetchLine(signal);
}

export interface Devices {
  devices: NetworkDevice[];
  /** Call after a change, so that every copy asks the hub again. */
  changed: () => void;
}

/** The devices the hub has seen, or null until it has answered. */
export function useDevices(): Devices | null {
  const { value, refetch } = usePolledWithRefetch(devicesRequest.load, NETWORK_POLL_MS);
  const tell = useCopies(NETWORK_ID, refetch);
  const changed = () => {
    devicesRequest.forget();
    tell();
  };
  return value ? { devices: value.devices, changed } : null;
}

/** The line report; null while there is none, and when the hub cannot say. */
export function useLine(): LineQuality | null {
  const { value } = usePolledWithRefetch(loadLine, LINE_POLL_MS);
  return value;
}
