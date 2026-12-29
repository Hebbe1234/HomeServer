import "@testing-library/jest-dom/vitest";
import { afterEach } from "vitest";

import { resetGuestMemory } from "./hooks/useGuest";

// The guest answer is kept between pages; not between tests.
afterEach(resetGuestMemory);
