// Test support: the first load of a lazy chunk can outlast a findBy wait on a busy host.
import { catalog } from "./catalog";

export async function loadSections(): Promise<void> {
  await Promise.all(catalog.map((m) => m.load()));
}
