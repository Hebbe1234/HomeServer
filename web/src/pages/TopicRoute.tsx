import { Component, lazy, Suspense, type ComponentType, type ErrorInfo, type ReactNode } from "react";

import { NotFoundPage } from "../components/SourcePage";
import { TOPICS } from "./topics";

// One lazy component per topic, built once. `load` is called through the topic so a
// replaced loader (tests) is honoured.
const lazyPages: Record<string, ComponentType | undefined> = Object.fromEntries(
  TOPICS.map((t) => [t.id, lazy(() => t.load())]),
);

class ChunkBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Topic page failed to load", error, info.componentStack);
  }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="source-page">
        <p className="source-error topic-error" role="alert">
          Could not load this page.
        </p>
        <button type="button" onClick={() => window.location.reload()}>
          Reload
        </button>
      </div>
    );
  }
}

/** A topic page, loaded on demand; an unknown id shows the not-found page. */
export function TopicRoute({ id }: { id: string }) {
  const topic = TOPICS.find((t) => t.id === id);
  if (!topic) return <NotFoundPage />;
  const Page = lazyPages[topic.id];
  if (!Page) return <NotFoundPage />;
  return (
    <ChunkBoundary key={id}>
      <Suspense fallback={<p className="empty">Loading…</p>}>
        <Page />
      </Suspense>
    </ChunkBoundary>
  );
}
