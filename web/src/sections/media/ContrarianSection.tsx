import { postContrarianVerdict, type ContrarianPick, type ContrarianVerdict } from "../../api/contrarian";
import { ContrarianCard } from "../../components/ContrarianCard";
import { useContrarian } from "../../hooks/useContrarian";
import { useAnswered } from "../answered";
import { usePageArea } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { useHidden } from "./filters";
import { useFilms } from "./library";
import { MediaBox } from "./MediaBox";
import { Mini } from "./rows";

interface Data {
  hidden: boolean;
  pick: ContrarianPick | null;
  answer: (id: number, verdict: ContrarianVerdict) => Promise<void>;
}

const VERDICTS: ContrarianVerdict[] = ["loved", "fine", "not_for_me"];
const SAID = { loved: "loved it", fine: "fine", not_for_me: "not for me" };

/** Short already, so the medium view is the card. */
function Card({ data: { hidden, pick, answer } }: ViewProps<Data>) {
  if (hidden) return null;
  return (
    <MediaBox>
      <ContrarianCard pick={pick} onVerdict={answer} />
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
    return {
      data: hidden || present ? { hidden, pick, answer } : null,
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
      />
    ),
  Medium: Card,
  Full: Card,
});
