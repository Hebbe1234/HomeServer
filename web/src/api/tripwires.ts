/** A fired tripwire the Day screen has not shown yet (from GET /today). */
export interface FiredTripwire {
  id: number;
  text: string;
  fired_at: string;
  fired_value: number | null;
}

/** Tell the hub the firing was shown, so /today stops offering it. Failures are ignored. */
export async function markTripwireShown(id: number): Promise<void> {
  try {
    await fetch(`/tripwires/${id}/shown`, { method: "POST" });
  } catch {
    // Offline: the note simply comes back on the next load.
  }
}
