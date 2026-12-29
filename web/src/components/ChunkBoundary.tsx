import { Component, type ErrorInfo, type ReactNode } from "react";

export function ReloadNotice() {
  return (
    <>
      <p className="source-error topic-error" role="alert">
        Could not load this page.
      </p>
      <button type="button" onClick={() => window.location.reload()}>
        Reload
      </button>
    </>
  );
}

/** A page whose code could not be fetched offers a reload instead of a blank screen. */
export class ChunkBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Page failed to load", error, info.componentStack);
  }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="source-page">
        <ReloadNotice />
      </div>
    );
  }
}
