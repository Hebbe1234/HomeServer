import { postContrarianVerdict, type ContrarianPick, type ContrarianVerdict } from "../../api/contrarian";
import { ContrarianCard } from "../../components/ContrarianCard";
import { InfoNote } from "../../components/InfoNote";
import { STREAMING_ATTRIBUTION } from "../../components/media/filmEntries";
import { useContrarian } from "../../hooks/useContrarian";
import { sectionHref } from "../../route";
import { useAnswered } from "../answered";
import { usePageArea } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { useHidden } from "./filters";
import { useFilms } from "./library";
import { useFilmRows } from "./pageRows";
import { MediaBox } from "./MediaBox";
import { Mini } from "./rows";

interface Data {
  hidden: boolean;
  pick: ContrarianPick | null;
  /** Credit TMDB and JustWatch here: no other row on the page does. */
  credit: boolean;
  answer: (id: number, verdict: ContrarianVerdict) => Promise<void>;
}

const VERDICTS: ContrarianVerdict[] = ["loved", "fine", "not_for_me"];
const SAID = { loved: "loved it", fine: "fine", not_for_me: "not for me" };

/** Short already, so the medium view is the card. */
function Card({ data: { hidden, pick, credit, answer } }: ViewProps<Data>) {
  if (hidden) return null;
  return (
    <MediaBox>
      <ContrarianCard pick={pick} onVerdict={answer} />
      {credit && pick && <InfoNote text={STREAMING_ATTRIBUTION} />}
    </MediaBox>
  );
}

export default defineSection<Data>({
  use: () => {
    // On the Media page it belongs with the film lists and is not shown without them.
    const onMedia = usePageArea() === "media";
    const { films } = useFilms(onMedia);
    const stored = useContrarian();
    // A verdict given in one copy shows in all of them.
    const [answered, add] = useAnswered("media-contrarian");
    const given = stored && VERDICTS.find((v) => answered.has(`${stored.id}:${v}`));
    const pick = stored && given ? { ...stored, verdict: given } : stored;
    const hidden = useHidden("movie");
    const present = pick !== null && (!onMedia || films !== null);
    const answer = (id: number, verdict: ContrarianVerdict) =>
      postContrarianVerdict(id, verdict).then(() => add(`${id}:${verdict}`));
    const credit = !useFilmRows().shows("media-streaming", "media-watchlist");
    return {
      data: hidden || present ? { hidden, pick, credit, answer } : null,
      relevant: !hidden && present,
      showWhenAlways: hidden,
    };
  },
  Mini: ({ data: { hidden, pick } }: ViewProps<Data>) =>
    hidden || !pick ? null : (
      <Mini
        title="Contrarian pick"
        lines={[
          `${pick.title}${pick.year != null ? ` (${pick.year})` : ""}`,
          pick.verdict
            ? `Your verdict: ${SAID[pick.verdict]}`
            : pick.available_on === "jellyfin"
              ? "In your Jellyfin library"
              : "On your streaming services",
        ]}
      >
        {/* The pick comes from TMDB, its services from JustWatch. */}
        <InfoNote text={STREAMING_ATTRIBUTION} />
        <a className="mini-open" href={sectionHref("media-contrarian")} aria-label="Open Contrarian pick">
          Open
        </a>
      </Mini>
    ),
  Medium: Card,
  Full: Card,
});
