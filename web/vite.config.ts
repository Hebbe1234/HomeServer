/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const FRONT_SECTION = /[\\/]src[\\/]sections[\\/]front[\\/][A-Za-z]+Section\.tsx$/;
const inFront = new Map<string, boolean>();

interface Importers {
  getModuleInfo: (id: string) => { importers: readonly string[]; dynamicImporters: readonly string[] } | null;
}

/** A front section, or a module that nothing but front sections imports (their cards and helpers). */
function onlyFront(id: string, context: Importers): boolean {
  const known = inFront.get(id);
  if (known !== undefined) return known;
  if (FRONT_SECTION.test(id)) return true;
  inFront.set(id, false); // an import cycle stays outside
  const info = context.getModuleInfo(id);
  const result =
    !!info &&
    info.importers.length > 0 &&
    info.dynamicImporters.length === 0 &&
    info.importers.every((importer) => onlyFront(importer, context));
  inFront.set(id, result);
  return result;
}

/** The default front page's sections in one file instead of one request each. */
const frontChunk = (id: string, context: Importers) => (onlyFront(id, context) ? "front" : null);

// Conservative target for older tablets and phones (Safari 15+, Chrome 80+).
export default defineConfig({
  plugins: [react()],
  build: {
    target: ["es2020", "safari15", "chrome80"],
    outDir: "dist",
    rolldownOptions: {
      output: {
        codeSplitting: {
          // Only what the group names: rolldown would otherwise move shared modules into it too.
          groups: [{ name: frontChunk, includeDependenciesRecursively: false }],
        },
      },
    },
  },
  server: {
    // `npm run dev` talks to a hub running on the dev machine.
    proxy: { "/health": "http://127.0.0.1:8000" },
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/setupTests.ts"],
    include: ["src/**/*.test.{ts,tsx}"], // e2e/ belongs to Playwright
  },
});
