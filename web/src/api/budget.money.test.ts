import { afterEach, describe, expect, it, vi } from "vitest";

import { formatMoney } from "./budget";

afterEach(() => vi.unstubAllGlobals());

describe("formatMoney on older browsers", () => {
  it("does not throw where a maximum below the currency's default minimum is rejected", () => {
    const Real = Intl.NumberFormat;
    // Safari before 15.4 keeps the currency's minimum of 2 and rejects a maximum of 0.
    function Old(locale: string, options: Intl.NumberFormatOptions) {
      if ((options.minimumFractionDigits ?? 2) > (options.maximumFractionDigits ?? 2)) {
        throw new RangeError("maximumFractionDigits value is out of range");
      }
      return new Real(locale, options);
    }
    vi.stubGlobal("Intl", { ...Intl, NumberFormat: Old });
    expect(formatMoney(1234.6, "DKK")).toContain("1.235");
  });
});
