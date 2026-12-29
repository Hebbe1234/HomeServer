// What the rows share: the short versions, and the word that a list is out of date.
import type { ReactNode } from "react";

import { InfoNote } from "../../components/InfoNote";
import { FilmRow } from "../../components/media/FilmRow";
import type { FilmEntry } from "../../components/media/filmEntries";
import { MEDIA_HREF } from "../../route";
import { usePageArea } from "../PageData";
import { useListDialog } from "./dialogs";
import { MediaBox } from "./MediaBox";

/** How many posters a row shows in the main column. */
export const FEW = 6;

export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** For the library: the Media page says it at the top, a row placed elsewhere says it itself. */
export function Stale({ when, text }: { when: boolean; text: string }) {
  return usePageArea() === "media" || !when ? null : <p className="source-stale">{text}</p>;
}

export const OUT_OF_DATE = "Out of date";

export const FILMS_STALE = "Your film lists are out of date.";
export const LIBRARY_STALE = "This data is out of date.";

export function MoreLink({ children, href = MEDIA_HREF }: { children: ReactNode; href?: string }) {
  return (
    <p className="media-more">
      <a href={href}>{children}</a>
    </p>
  );
}

export function Mini({ title, lines, children }: { title: string; lines: (string | null)[]; children?: ReactNode }) {
  return (
    <section className="mini-section" aria-label={title}>
      <h2 className="mini-title">{title}</h2>
      {lines.map((line) => line !== null && <p key={line} className="mini-line">{line}</p>)}
      {children}
    </section>
  );
}

/** A row of films from the lists, all of it or the first few with a link to the rest. */
export function ListRow({
  title,
  films,
  short,
  stale,
  attribution,
}: {
  title: string;
  films: FilmEntry[];
  short?: boolean;
  stale: boolean;
  attribution?: string | undefined;
}) {
  const { open, dialog } = useListDialog();
  return (
    <MediaBox>
      {stale && <p className="source-stale">{FILMS_STALE}</p>}
      <FilmRow title={title} films={short ? films.slice(0, FEW) : films} onOpen={open} />
      {attribution !== undefined && <InfoNote text={attribution} />}
      {short && <MoreLink>See all in Media</MoreLink>}
      {dialog}
    </MediaBox>
  );
}
