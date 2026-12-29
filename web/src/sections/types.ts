import type { ComponentType } from "react";

import type { AreaId } from "./layout";

export type View = "mini" | "medium" | "full";

export interface SectionState<T> {
  /** null: no answer yet. */
  data: T | null;
  relevant: boolean;
  urgent?: boolean;
  /** Not due now, but there is something to show when the owner chose Always show. */
  showWhenAlways?: boolean;
}

export interface ViewProps<T> {
  data: T;
  always: boolean;
}

export interface SectionModule<T> {
  use: () => SectionState<T>;
  Mini: ComponentType<ViewProps<T>>;
  Medium: ComponentType<ViewProps<T>>;
  Full: ComponentType<ViewProps<T>>;
}

/** A section whatever its data: the one place `any` is allowed. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type AnySection = SectionModule<any>;

/** Checks a section's views against its data type, then forgets the type. */
export function defineSection<T>(m: SectionModule<T>): AnySection {
  return m;
}

export interface SectionMeta {
  id: string;
  label: string;
  description: string;
  private: boolean;
  /** Default place; null starts in "Not shown". */
  area: AreaId | null;
  /** Takes part in the note budget, as today. */
  folds?: boolean;
  /** Reads useTodayData(). */
  today?: boolean;
  load: () => Promise<{ default: AnySection }>;
}
