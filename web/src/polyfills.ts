// The owner's phone runs Chrome 83. Array.at (Chrome 92), AbortSignal.any (Chrome 116, Safari 17.4) and AbortSignal.timeout (Chrome 103, Safari 16) are
// newer than the browsers we build for, and the build only lowers syntax, never adds APIs. Without
// them every loader throws before it sends its request and its card silently never appears.
// Import this before anything else.

export function installPolyfills(): void {
  if (typeof Array.prototype.at !== "function") {
    // Chrome 92. Defined, not assigned, so it does not show up when arrays are enumerated.
    Object.defineProperty(Array.prototype, "at", {
      configurable: true,
      writable: true,
      value(this: unknown[], index: number) {
        return this[index < 0 ? this.length + index : index];
      },
    });
  }
  if (typeof AbortSignal.timeout !== "function") {
    AbortSignal.timeout = (milliseconds: number) => {
      const controller = new AbortController();
      setTimeout(() => controller.abort(new DOMException("signal timed out", "TimeoutError")), milliseconds);
      return controller.signal;
    };
  }
  if (typeof AbortSignal.any !== "function") {
    AbortSignal.any = (signals: AbortSignal[]) => {
      const controller = new AbortController();
      const done = signals.find((signal) => signal.aborted);
      if (done) controller.abort(done.reason);
      for (const signal of signals) {
        // The listener removes itself once the combined signal aborts.
        signal.addEventListener("abort", () => controller.abort(signal.reason), { signal: controller.signal });
      }
      return controller.signal;
    };
  }
}

installPolyfills();
