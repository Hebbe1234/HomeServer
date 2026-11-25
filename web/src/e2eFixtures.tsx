import { SourcePage } from "./components/SourcePage";
import { registerSourcePage } from "./pages/registry";

/** One fake source page for the browser tests; only built in with `VITE_E2E_FIXTURES=1`. */
export function registerE2eFixtures(): void {
  registerSourcePage({
    id: "fixture",
    label: "Fixture",
    Page: () => (
      <SourcePage label="Fixture" now={new Date()}>
        <p>Fixture page content</p>
      </SourcePage>
    ),
  });
}
