// Test support: the first load of a lazy chunk can outlast a findBy wait on a busy host.
import { catalog } from "./catalog";

/** Also makes `load` answer at once: importing again takes turns that no test can count. */
export async function loadSections(): Promise<void> {
  await Promise.all(
    catalog.map(async (m) => {
      const module = await m.load();
      m.load = () => Promise.resolve(module);
    }),
  );
}
