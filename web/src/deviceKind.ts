export type DeviceKind = "kiosk" | "phone" | "laptop";

const KEY = "homeserver.device";
const PHONE_MAX_WIDTH = 700;

/**
 * What kind of screen this is. The wall tablet is marked once by opening the page with `?device=kiosk`
 * (remembered in localStorage; `?device=auto` clears it). Anything else is a phone when narrow, else a laptop.
 */
export function deviceKind(): DeviceKind {
  try {
    const asked = new URLSearchParams(window.location.search).get("device");
    if (asked === "kiosk") localStorage.setItem(KEY, "kiosk");
    else if (asked === "auto") localStorage.removeItem(KEY);
    if (localStorage.getItem(KEY) === "kiosk") return "kiosk";
  } catch {
    // storage blocked: fall through to the size guess
  }
  return window.innerWidth <= PHONE_MAX_WIDTH ? "phone" : "laptop";
}
