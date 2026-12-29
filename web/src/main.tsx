import "./polyfills";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";
import { installAuthFetch } from "./auth";
import { AuthGate } from "./components/AuthGate";
import "./pages/BooksPage";
import "./pages/LibraryPage";
import { registerE2eFixtures } from "./e2eFixtures";
import { registerSourcePages } from "./pages";
import { parseRoute } from "./route";
import { preloadFront } from "./sections/preload";
import "./styles.css";

registerSourcePages();
installAuthFetch();

// Before the sign-in check has answered; only code is fetched.
if (parseRoute(window.location.hash).kind === "day") preloadFront();

// The browser tests need one registered source page; the real build has none of this.
if (import.meta.env.VITE_E2E_FIXTURES) registerE2eFixtures();

const root = document.getElementById("root");
if (!root) throw new Error("missing #root element");
createRoot(root).render(
  <StrictMode>
    <AuthGate>
      <App />
    </AuthGate>
  </StrictMode>,
);
