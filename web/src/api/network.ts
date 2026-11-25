// Types mirror the hub's GET/PATCH /network/devices (src/homeserver/api/network.py).

export interface NetworkDevice {
  mac: string;
  name: string | null;
  known: boolean;
  ip: string;
  hostname: string;
  vendor: string | null;
  online: boolean;
  first_seen: string;
  last_seen: string;
}

export interface NetworkDevices {
  devices: NetworkDevice[];
  online: number;
  unknown_online: number;
  who_is_home: string[];
}

const TIMEOUT_MS = 15_000;

function isDevices(value: unknown): value is NetworkDevices {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return Array.isArray(v.devices) && typeof v.online === "number" && typeof v.unknown_online === "number";
}

/** Load the device list. Rejects on any failure. */
export async function fetchNetworkDevices(signal?: AbortSignal): Promise<NetworkDevices> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/network/devices", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isDevices(body)) throw new Error("the hub's answer is not a device list");
  return body;
}

/** Set the hub's own name and/or known flag for a device. Rejects on any failure. */
export async function patchNetworkDevice(
  mac: string,
  change: { name?: string | null; known?: boolean },
): Promise<NetworkDevice> {
  const response = await fetch(`/network/devices/${encodeURIComponent(mac)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(change),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return (await response.json()) as NetworkDevice;
}
