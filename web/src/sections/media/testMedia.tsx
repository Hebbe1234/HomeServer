// Test support: the two Media pages as the app draws them.
import { LayoutProvider } from "../../hooks/useLayout";
import { useRoute } from "../../route";
import { catalog } from "../catalog";
import MediaScreen from "./MediaScreen";

/** The section code is fetched before the tests, so that the first of them does not wait for it. */
export async function loadMedia() {
  await Promise.all(catalog.filter((m) => m.id.startsWith("media-")).map((m) => m.load()));
}

function Screen({ view }: { view: "storage" | undefined }) {
  const route = useRoute();
  // Until a button has changed the address, the view asked for.
  return <MediaScreen view={route.kind === "media" ? route.view : view} />;
}

export function MediaPage({ view }: { view?: "storage" }) {
  return (
    <LayoutProvider catalog={catalog}>
      <Screen view={view} />
    </LayoutProvider>
  );
}
