import { createContext, useContext, useEffect, useId, useState, type ReactNode } from "react";

import { fetchPerson, type PersonCard } from "../../api/person";

/** The person a page is about; absent outside the Person page. */
const SubjectContext = createContext<string | null>(null);

export function PersonSubject({ name, children }: { name: string; children: ReactNode }) {
  return <SubjectContext.Provider value={name}>{children}</SubjectContext.Provider>;
}

const STORED_KEY = "person-section-name";

function readStored(): string | null {
  try {
    return localStorage.getItem(STORED_KEY) || null;
  } catch {
    return null;
  }
}

/** Written only when the owner answers "which person?", never by drawing a section. */
export function rememberPerson(name: string): void {
  try {
    localStorage.setItem(STORED_KEY, name);
  } catch {
    // Private mode: the choice lasts until the page is closed.
  }
  listeners.forEach((tell) => tell(name));
}

const listeners = new Set<(name: string) => void>();

/** The person of the Person page, or else the one the owner chose for a copy placed elsewhere (null: none yet). */
export function usePersonName(): string | null {
  const fromPage = useContext(SubjectContext);
  const [chosen, setChosen] = useState<string | null>(readStored);
  useEffect(() => {
    listeners.add(setChosen);
    return () => {
      listeners.delete(setChosen);
    };
  }, []);
  return fromPage ?? chosen;
}

/** True for the sections of the Person page, which are about its person and offer no other. */
export function useOnPersonPage(): boolean {
  return useContext(SubjectContext) !== null;
}

export const PERSON_POLL_MS = 5 * 60_000;

const inFlight = new Map<string, Promise<PersonCard | null>>();

/** One request per name for every section that asks while it is in flight. */
function loadCard(name: string): Promise<PersonCard | null> {
  const old = inFlight.get(name);
  if (old) return old;
  const mine = fetchPerson(name);
  inFlight.set(name, mine);
  const clear = () => {
    if (inFlight.get(name) === mine) inFlight.delete(name);
  };
  mine.then(clear, clear);
  return mine;
}

export interface PersonState {
  /** Nothing asked yet for this name. */
  loading: boolean;
  /** The hub could not be reached, and nothing good arrived since. */
  failed: boolean;
  /** Null when the hub does not know the person. */
  card: PersonCard | null;
}

const LOADING: PersonState = { loading: true, failed: false, card: null };

/** The card of one person, polled. A result for another name is stale and never shown. */
export function usePersonCard(name: string | null): PersonState {
  const [state, setState] = useState<{ name: string; value: PersonState } | null>(null);
  useEffect(() => {
    if (name === null) return;
    let alive = true;
    const run = () =>
      loadCard(name).then(
        (card) => alive && setState({ name, value: { loading: false, failed: false, card } }),
        () =>
          alive &&
          setState((old) => ({
            name,
            value: old?.name === name ? { ...old.value, loading: false, failed: old.value.card === null } : { loading: false, failed: true, card: null },
          })),
      );
    run();
    const timer = setInterval(run, PERSON_POLL_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") run();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      alive = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [name]);
  return state !== null && state.name === name ? state.value : LOADING;
}

/** Asks which person, for a copy of a section placed outside the Person page. */
export function AskPerson({ onDone }: { onDone?: () => void }) {
  const id = useId();
  const [text, setText] = useState("");
  return (
    <form
      className="person-ask"
      onSubmit={(e) => {
        e.preventDefault();
        const name = text.trim();
        if (!name) return;
        rememberPerson(name);
        onDone?.();
      }}
    >
      <label htmlFor={id}>Which person?</label>{" "}
      <input id={id} value={text} onChange={(e) => setText(e.target.value)} autoComplete="off" />{" "}
      <button type="submit">Show</button>
    </form>
  );
}
