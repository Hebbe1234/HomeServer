// Mirrors the hub's GET /pet (src/homeserver/api/pet.py).

export type PetMood = "happy" | "sleepy" | "hungry" | "dirty" | "unwell" | "unknown";
export type Accessory = "scarf" | "hat" | "glasses" | "crown";

export interface PetMeter {
  name: "fed" | "rested" | "clean" | "well";
  ok: boolean | null;
  reason: string | null;
}

export interface BoxPetData {
  mood: PetMood;
  cause: string | null;
  meters: PetMeter[];
  as_of: string;
  streak: number;
  longest_streak: number;
  accessories: Accessory[];
}

const TIMEOUT_MS = 15_000;
const MOODS = ["happy", "sleepy", "hungry", "dirty", "unwell", "unknown"];
const ACCESSORIES = ["scarf", "hat", "glasses", "crown"];

function isMeter(value: unknown): value is PetMeter {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.name === "string" && (v.ok === null || typeof v.ok === "boolean");
}

function isBoxPet(value: unknown): value is BoxPetData {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.mood === "string" &&
    MOODS.includes(v.mood) &&
    (v.cause === null || typeof v.cause === "string") &&
    Array.isArray(v.meters) &&
    v.meters.every(isMeter) &&
    typeof v.streak === "number" &&
    typeof v.longest_streak === "number" &&
    Array.isArray(v.accessories) &&
    v.accessories.every((a) => typeof a === "string" && ACCESSORIES.includes(a))
  );
}

/** Load the box pet. Rejects on any failure; the pet then simply stays hidden. */
export async function fetchBoxPet(signal?: AbortSignal): Promise<BoxPetData> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/pet", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isBoxPet(body)) throw new Error("the hub's answer is not a box pet");
  return body;
}
