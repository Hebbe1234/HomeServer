import { useEffect, useRef, useState } from "react";

import { fetchSearch, parseSnippet, type SearchAnswer } from "../api/search";
import { getSourcePage } from "../pages/registry";
import { sourceHref } from "../route";

export const SEARCH_DEBOUNCE_MS = 250;

type State = { kind: "idle" } | { kind: "loading" } | { kind: "error" } | { kind: "done"; answer: SearchAnswer };

/** Search field with grouped results. `/` focuses it, Esc clears and closes it. */
export function SearchBox() {
  const [query, setQuery] = useState("");
  const [state, setState] = useState<State>({ kind: "idle" });
  const input = useRef<HTMLInputElement>(null);
  const term = query.trim();

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing = target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
      // Two copies can be on one page: the first to take the key keeps it.
      if (event.key === "/" && !event.defaultPrevented && !typing && !event.metaKey && !event.ctrlKey && !event.altKey) {
        event.preventDefault();
        input.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (term.length < 2) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setState({ kind: "loading" });
      fetchSearch(term, controller.signal).then(
        (answer) => {
          if (!controller.signal.aborted) setState({ kind: "done", answer });
        },
        () => {
          if (!controller.signal.aborted) setState({ kind: "error" });
        },
      );
    }, SEARCH_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [term]);

  const close = () => {
    setQuery("");
    setState({ kind: "idle" });
    input.current?.blur();
  };
  const show = term.length >= 2 ? state : { kind: "idle" as const };

  return (
    <search className="search" aria-label="Search">
      <input
        ref={input}
        className="search-input"
        type="search"
        placeholder="Search (press /)"
        aria-label="Search the hub"
        autoComplete="off"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            event.stopPropagation();
            close();
          }
        }}
      />
      {show.kind === "loading" && <p className="search-note">Searching…</p>}
      {show.kind === "error" && (
        <p className="search-note" role="alert">
          Search is not available right now.
        </p>
      )}
      {show.kind === "done" && show.answer.total === 0 && (
        <p className="search-note">No results for “{show.answer.query}”.</p>
      )}
      {show.kind === "done" && show.answer.groups.length > 0 && (
        <div className="search-results">
          {show.answer.groups.map((group) => (
            <section key={group.source} className="search-group" aria-label={getSourcePage(group.source)?.label ?? group.source}>
              <h2 className="search-group-title">
                {getSourcePage(group.source)?.label ?? group.source}{" "}
                <span className="search-count">{group.total}</span>
              </h2>
              <ul>
                {group.results.map((r) => {
                  const body = (
                    <>
                      <span className="search-title">{r.title}</span>
                      {r.day && <span className="search-day"> {r.day}</span>}
                      <span className="search-snippet">
                        {parseSnippet(r.snippet).map((p, i) => (p.mark ? <mark key={i}>{p.text}</mark> : p.text))}
                      </span>
                    </>
                  );
                  return (
                    <li key={r.ref}>
                      {r.page ? (
                        <a className="search-hit" href={sourceHref(r.page)} onClick={close}>
                          {body}
                        </a>
                      ) : (
                        <div className="search-hit">{body}</div>
                      )}
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
        </div>
      )}
    </search>
  );
}
