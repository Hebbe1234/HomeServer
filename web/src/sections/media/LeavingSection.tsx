import { decideShelfTrim, type ShelfTrim, type TrimDecision } from "../../api/shelfTrim";
import { ShelfTrimCard } from "../../components/ShelfTrimCard";
import { useShelfTrim } from "../../hooks/useShelfTrim";
import { MEDIA_STORAGE_HREF } from "../../route";
import { useAnswered } from "../answered";
import { defineSection, type ViewProps } from "../types";
import { MediaBox } from "./MediaBox";
import { Mini, MoreLink, plural } from "./rows";

interface Data {
  trim: ShelfTrim;
  decide: (key: string, decision: TrimDecision, confirm: boolean) => Promise<void>;
}

/** Longer than the hub poll, so an old answer does not bring a decided title back. */
const DECIDED_MS = 60 * 60_000;
const FIRST = 3;

function Card({ data, short }: { data: Data; short?: boolean }) {
  return (
    <MediaBox>
      <ShelfTrimCard trim={data.trim} onDecide={data.decide} limit={short ? FIRST : undefined} />
      {short && data.trim.candidates.length > FIRST && (
        <MoreLink href={MEDIA_STORAGE_HREF}>See all {data.trim.candidates.length} in Media storage</MoreLink>
      )}
    </MediaBox>
  );
}

export default defineSection<Data>({
  use: () => {
    const trim = useShelfTrim();
    // A title decided in one copy leaves all of them.
    const [decided, add] = useAnswered("media-leaving");
    const open = trim?.candidates.filter((c) => !decided.has(c.key)) ?? [];
    const decide = (key: string, decision: TrimDecision, confirm: boolean) =>
      decideShelfTrim(key, decision, confirm).then(() => add(key, DECIDED_MS));
    return {
      data: trim && open.length > 0 ? { trim: { ...trim, candidates: open }, decide } : null,
      relevant: open.length > 0,
    };
  },
  Mini: ({ data: { trim } }: ViewProps<Data>) => {
    const total = trim.candidates.reduce((sum, c) => sum + c.size_gb, 0);
    return (
      <Mini
        title="Leaving soon"
        lines={[
          `${plural(trim.candidates.length, "title")}, ${total.toFixed(1)} GB could be freed`,
          `First: ${trim.candidates[0]?.title}`,
        ]}
      />
    );
  },
  Medium: ({ data }: ViewProps<Data>) => <Card data={data} short />,
  Full: ({ data }: ViewProps<Data>) => <Card data={data} />,
});
