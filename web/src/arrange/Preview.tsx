import { useEffect, useRef, type ReactNode, type SyntheticEvent } from "react";

import { PageData, PreviewContext, useSectionGuest } from "../sections/PageData";
import { SectionHost } from "../sections/SectionHost";
import type { SectionMeta, View } from "../sections/types";

const CONTROLS = "a[href], button, input, select, textarea, summary, iframe, audio, video, [tabindex], [contenteditable]";

const VIEWS: { view: View; title: string }[] = [
  { view: "mini", title: "Mini, in the home sidebar" },
  { view: "medium", title: "Medium, in the home main column" },
  { view: "full", title: "Full, on a page of its own" },
];

function swallow(event: SyntheticEvent) {
  event.preventDefault();
  event.stopPropagation();
}

/** For looking only. Chrome 83 has no `inert`, so clicks, focus and Tab are also stopped by hand. */
function Inert({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    element.setAttribute("inert", "");
    const still = () => {
      element.querySelectorAll(CONTROLS).forEach((control) => {
        if (control.getAttribute("tabindex") !== "-1") control.setAttribute("tabindex", "-1");
      });
    };
    still();
    const observer = new MutationObserver(still);
    observer.observe(element, { childList: true, subtree: true, attributes: true, attributeFilter: ["tabindex", "href"] });
    return () => observer.disconnect();
  }, []);
  return (
    <div
      ref={ref}
      className="arr-inert"
      onClickCapture={swallow}
      onSubmitCapture={swallow}
      onFocusCapture={(e) => (e.target as HTMLElement).blur()}
    >
      {children}
    </div>
  );
}

function Views({ meta }: { meta: SectionMeta }) {
  const { guestOn } = useSectionGuest();
  if (meta.private && guestOn) {
    return <p className="arr-note">Hidden while guest mode is on, so there is no preview.</p>;
  }
  return (
    <>
      {VIEWS.map(({ view, title }) => (
        <div key={view} className={`arr-view arr-view-${view}`}>
          <h3 className="arr-view-title">{title}</h3>
          <Inert>
            <SectionHost meta={meta} view={view} always track={false} />
          </Inert>
        </div>
      ))}
    </>
  );
}

export function Preview({ meta }: { meta: SectionMeta }) {
  return (
    <PreviewContext.Provider value>
      <PageData needsToday={meta.today === true}>
        {/* The page's own look for section links, as on a real page. */}
        <div className="source-page arr-preview">
          <Views meta={meta} />
        </div>
      </PageData>
    </PreviewContext.Provider>
  );
}
