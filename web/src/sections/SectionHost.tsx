import {
  Component,
  createContext,
  lazy,
  Suspense,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ComponentType,
  type ContextType,
  type ErrorInfo,
  type LazyExoticComponent,
  type ReactNode,
} from "react";

import { TrackedCard } from "../components/TrackedCard";
import { ADMIN_HREF, sectionHref } from "../route";
import { useAdminToken } from "./adminToken";
import { useSectionGuest } from "./PageData";
import type { AnySection, SectionMeta, View } from "./types";

/** How far below the screen a waiting section starts to load. */
const NEAR = "800px";
/** How long a failed section waits before it tries again by itself. */
const RETRY_MS = 5 * 60_000;

/**
 * For a page that reports failed downloads itself. Called with the section's id; returns how to take
 * the report back, or undefined to leave the message to the section.
 */
export const LoadFailures = createContext<((id: string) => (() => void) | undefined) | null>(null);

/** The section's code could not be fetched, as opposed to failing while it drew. */
class LoadError extends Error {}

export type ReportState = (id: string, present: boolean, urgent: boolean) => void;

interface BodyProps {
  meta: SectionMeta;
  view: View;
  always: boolean;
  /** Folded away by the note budget: the section still runs, but draws nothing. */
  folded: boolean;
  track: boolean;
  onState: ReportState | undefined;
}

function Slot({ id, track, children }: { id: string; track: boolean; children: ReactNode }) {
  return (
    <div className="slot" data-slot={id}>
      {track ? <TrackedCard id={id}>{children}</TrackedCard> : children}
    </div>
  );
}

/** Adds "Open" below a mini that has no link or button of its own to tap. */
function MiniFrame({ meta, children }: { meta: SectionMeta; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [acts, setActs] = useState(false);
  // Before paint, and again when the view changes on its own, so the link never flickers.
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    const check = () => setActs(element.querySelector("a[href], button") !== null);
    check();
    const observer = new MutationObserver(check);
    observer.observe(element, { childList: true, subtree: true, attributes: true, attributeFilter: ["href"] });
    return () => observer.disconnect();
  }, []);
  return (
    <>
      <div ref={ref}>{children}</div>
      {!acts && meta.openLink !== false && (
        <a className="mini-open" href={sectionHref(meta.id)} aria-label={`Open ${meta.label}`}>
          Open
        </a>
      )}
    </>
  );
}

/** The component behind a loaded module; `use` is a hook, so it runs here, one instance per section. */
function bodyFor(module: AnySection): ComponentType<BodyProps> {
  return function SectionBody({ meta, view, always, folded, track, onState }: BodyProps) {
    const state = module.use();
    const present = state.data !== null && state.relevant;
    const urgent = present && state.urgent === true;
    useLayoutEffect(() => {
      if (!onState) return;
      onState(meta.id, present, urgent);
      return () => onState(meta.id, false, false);
    }, [onState, meta.id, present, urgent]);

    if (folded || (!present && !always)) return null;
    const Drawn = view === "mini" ? module.Mini : view === "medium" ? module.Medium : module.Full;
    // Drawn, but still not "present": the note budget sees only what is due.
    const drawn = present || (always && state.showWhenAlways === true && state.data !== null);
    const content = drawn ? (
      <Drawn data={state.data} always={always} />
    ) : (
      <section className="mini-section">
        <h2 className="mini-title">{meta.label}</h2>
        <p className="mini-line quiet-line">{state.data === null ? "No data yet" : "Nothing right now"}</p>
      </section>
    );
    return <Slot id={meta.id} track={track}>{view === "mini" ? <MiniFrame meta={meta}>{content}</MiniFrame> : content}</Slot>;
  };
}

const loaded = new WeakMap<SectionMeta, LazyExoticComponent<ComponentType<BodyProps>>>();

function lazyBody(meta: SectionMeta): LazyExoticComponent<ComponentType<BodyProps>> {
  let body = loaded.get(meta);
  if (!body) {
    body = lazy(() =>
      meta.load().then(
        (module) => ({ default: bodyFor(module.default) }),
        (error: unknown) => {
          loaded.delete(meta); // the next mount tries again
          throw new LoadError(String(error));
        },
      ),
    );
    loaded.set(meta, body);
  }
  return body;
}

class SectionBoundary extends Component<
  { meta: SectionMeta; children: ReactNode },
  { failed: boolean; reported: boolean }
> {
  static contextType = LoadFailures;
  declare context: ContextType<typeof LoadFailures>;
  state = { failed: false, reported: false };
  private withdraw: (() => void) | undefined;
  private timer: ReturnType<typeof setTimeout> | undefined;
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(`Section ${this.props.meta.id} failed`, error, info.componentStack);
    // Screens stay open for days: try again later, or when someone comes back to the page.
    this.stopWaiting();
    this.timer = setTimeout(this.retry, RETRY_MS);
    document.addEventListener("visibilitychange", this.onVisible);
    if (error instanceof LoadError) {
      this.withdraw = this.context?.(this.props.meta.id);
      if (this.withdraw) this.setState({ reported: true });
    }
  }
  componentWillUnmount() {
    this.stopWaiting();
  }
  private stopWaiting() {
    clearTimeout(this.timer);
    document.removeEventListener("visibilitychange", this.onVisible);
    this.withdraw?.();
    this.withdraw = undefined;
  }
  private retry = () => {
    this.stopWaiting();
    this.setState({ failed: false, reported: false }); // mounts the children afresh
  };
  private onVisible = () => {
    if (document.visibilityState === "visible") this.retry();
  };
  render() {
    if (!this.state.failed) return this.props.children;
    if (this.state.reported) return null;
    const { id, label } = this.props.meta;
    return (
      <div className="slot" data-slot={id}>
        <p className="source-error section-error" role="alert">
          Could not show {label}.
        </p>
      </div>
    );
  }
}

function Attempt({ waiting, ...props }: BodyProps & { waiting: ReactNode }) {
  // Held for this attempt: a failed load must not be retried on every redraw.
  const [Body] = useState(() => lazyBody(props.meta));
  return (
    <Suspense fallback={waiting}>
      <Body {...props} />
    </Suspense>
  );
}

function Loaded(props: BodyProps & { waiting: ReactNode }) {
  return (
    <SectionBoundary meta={props.meta}>
      <Attempt {...props} />
    </SectionBoundary>
  );
}

/** Holds back a section far down the page until it is nearly in view. */
function Deferred(props: BodyProps) {
  const [near, setNear] = useState(() => typeof IntersectionObserver === "undefined");
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (near || !ref.current) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) setNear(true);
      },
      { rootMargin: NEAR },
    );
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [near]);
  const placeholder = <div className="section-placeholder" />;
  if (!near) return <div ref={ref} className="section-placeholder" />;
  return <Loaded {...props} waiting={placeholder} />;
}

/** A section that needs the admin token: without one only the way to get it, and nothing is run. */
function TokenGate({ meta, children }: { meta: SectionMeta; children: ReactNode }) {
  if (useAdminToken().token !== null) return children;
  return (
    <div className="slot" data-slot={meta.id}>
      <section className="mini-section" aria-label={meta.label}>
        <h2 className="mini-title">{meta.label}</h2>
        <p className="mini-line">
          <a href={ADMIN_HREF}>Unlock in Admin</a>
        </p>
      </section>
    </div>
  );
}

/** One section in one place. A private one does not exist at all while a guest might be looking. */
export function SectionHost({
  meta,
  view,
  always,
  folded = false,
  defer = false,
  track = true,
  onState,
}: {
  meta: SectionMeta;
  view: View;
  always: boolean;
  folded?: boolean;
  defer?: boolean;
  /** false: looking at it does not count as using it, as in a preview. */
  track?: boolean;
  onState?: ReportState;
}) {
  const { guestOn } = useSectionGuest();
  // A section first drawn without waiting stays so, even if it moves further down.
  const [wait] = useState(defer);
  const frame = view === "medium" ? meta.frame : undefined;
  const props = { meta, view, always, folded, track, onState };
  let content: ReactNode = null;
  if (!(meta.private && guestOn)) content = wait ? <Deferred {...props} /> : <Loaded {...props} waiting={null} />;
  if (content && meta.needsToken) content = <TokenGate meta={meta}>{content}</TokenGate>;
  return frame ? <div className={frame}>{content}</div> : content;
}
