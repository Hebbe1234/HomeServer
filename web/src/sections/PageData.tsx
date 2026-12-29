import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { setGuestMode } from "../api/guestMode";
import { MAX_DAY_OFFSET } from "../components/DayNav";
import { addDays, isoDate } from "../format";
import { useGuestActive } from "../hooks/useGuest";
import { useNow } from "../hooks/useNow";
import { useToday, type UseToday } from "../hooks/useToday";
import type { AreaId } from "./layout";

export interface SectionGuest {
  /** The hub has said whether guest mode is on. */
  known: boolean;
  /** True while unknown: private things are hidden on doubt. */
  guestOn: boolean;
  /** It has been known at some point since this page was opened, even if it is not now. */
  wasKnown: boolean;
  toggle: (on: boolean) => Promise<void>;
}

export interface Day {
  offset: number;
  setOffset: (offset: number) => void;
}

const nothing = () => {};
const NO_TODAY: UseToday = { data: null, lastGoodAt: null, error: null, loading: false, refetch: nothing };

const NowContext = createContext<Date | null>(null);
const GuestContext = createContext<SectionGuest | null>(null);
const TodayContext = createContext<UseToday>(NO_TODAY);
const DayContext = createContext<Day>({ offset: 0, setOffset: nothing });

interface Published {
  date: string | undefined;
  today: UseToday;
}

/** Polls /today for its parent. A component, so that a page without such sections asks nothing. */
function TodayPoller({ date, onAnswer }: { date: string | undefined; onAnswer: (p: Published) => void }) {
  const { data, lastGoodAt, error, loading, refetch } = useToday(date);
  useEffect(() => {
    onAnswer({ date, today: { data, lastGoodAt, error, loading, refetch } });
  }, [date, data, lastGoodAt, error, loading, refetch, onAnswer]);
  return null;
}

/** The shared guest poll, saying whether the answer is known and able to change it. */
function useGuestSwitch(onToggled: () => void): SectionGuest {
  const [active, setActive] = useGuestActive();
  const toggle = useCallback(
    async (on: boolean) => {
      setActive((await setGuestMode(on)).active);
      onToggled();
    },
    [setActive, onToggled],
  );
  // Adjusted while rendering, so no render sees a known status without it.
  const [been, setBeen] = useState(false);
  if (active !== null && !been) setBeen(true);
  const wasKnown = been || active !== null;
  return useMemo(() => ({ known: active !== null, guestOn: active ?? true, wasKnown, toggle }), [active, wasKnown, toggle]);
}

/** One clock, guest poll and /today poll per page, shared by its sections. */
export function PageData({ needsToday, children }: { needsToday: boolean; children: ReactNode }) {
  const now = useNow();
  const [offset, setStored] = useState(0);
  const setOffset = useCallback((n: number) => setStored(Math.min(MAX_DAY_OFFSET, Math.max(0, n))), []);
  // Offset 0 is the hub's own today (no date parameter); later days are today's date plus offset.
  const date = offset === 0 ? undefined : addDays(isoDate(now), offset);

  const [published, setPublished] = useState<Published | null>(null);
  const refetch = published?.today.refetch ?? nothing;
  const today = useMemo<UseToday>(() => {
    if (!needsToday) return NO_TODAY;
    if (published && published.date === date) return published.today;
    // Not answered for this date yet: never another day's items.
    return { data: null, lastGoodAt: published?.today.lastGoodAt ?? null, error: null, loading: true, refetch };
  }, [needsToday, published, date, refetch]);

  const latestRefetch = useRef(refetch);
  useEffect(() => {
    latestRefetch.current = refetch;
  }, [refetch]);
  const refetchNow = useCallback(() => latestRefetch.current(), []);
  const guest = useGuestSwitch(refetchNow);
  const day = useMemo(() => ({ offset, setOffset }), [offset, setOffset]);

  return (
    <NowContext.Provider value={now}>
      <GuestContext.Provider value={guest}>
        <DayContext.Provider value={day}>
          <TodayContext.Provider value={today}>
            {needsToday && <TodayPoller date={date} onAnswer={setPublished} />}
            {children}
          </TodayContext.Provider>
        </DayContext.Provider>
      </GuestContext.Provider>
    </NowContext.Provider>
  );
}

export function useSectionNow(): Date {
  const now = useContext(NowContext);
  if (!now) throw new Error("PageData is missing");
  return now;
}

export function useSectionGuest(): SectionGuest {
  const guest = useContext(GuestContext);
  if (!guest) throw new Error("PageData is missing");
  return guest;
}

export function useTodayData(): UseToday {
  return useContext(TodayContext);
}

/** Set around the previews of the Arrange page. */
export const PreviewContext = createContext(false);

/** True in a preview, which is for looking only: report nothing to the hub from there. */
export function useInPreview(): boolean {
  return useContext(PreviewContext);
}

/** Set by Area around its sections. */
export const PageAreaContext = createContext<AreaId | null>(null);

/** The area this section is drawn in; null on #/x/<id> and in Arrange previews. */
export function usePageArea(): AreaId | null {
  const area = useContext(PageAreaContext);
  return useInPreview() ? null : area;
}

export function useDay(): Day {
  return useContext(DayContext);
}
