// One-tap reasons for an approve/reject (#1492). The id is what the taste ledger parses from the
// `reason: <id>` comment line, so keep it in step with `REASONS` in src/homeserver/taste.py.
export const REASON_CHIPS = [
  { id: "not-for-me", label: "Not for me" },
  { id: "too-creepy", label: "Too creepy" },
  { id: "too-big", label: "Too big" },
  { id: "already-have-it", label: "Already have it" },
  { id: "later", label: "Later" },
  { id: "wrong-tone", label: "Wrong tone" },
  { id: "delight", label: "Delight" },
  { id: "utility", label: "Utility" },
  { id: "reliability", label: "Reliability" },
] as const;

export type ReasonChip = (typeof REASON_CHIPS)[number]["id"];

export const reasonLine = (chip: ReasonChip): string => `reason: ${chip}`;

export function omit(map: Readonly<Record<number, ReasonChip>>, key: number): Record<number, ReasonChip> {
  const rest = { ...map };
  delete rest[key];
  return rest;
}
