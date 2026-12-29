import type { SourceBadge } from "../../api/sourceBadges";
import { SourcesRow } from "../../components/SourcesRow";
import { useEdition } from "../../hooks/useEdition";
import { useNewSources } from "../../hooks/useNewSources";
import { useSourceBadges } from "../../hooks/useSourceBadges";
import { getSourcePage } from "../../pages/registry";
import { defineSection, type ViewProps } from "../types";

const MINI_NAMES = 3;

interface Data {
  badges: SourceBadge[] | null;
  fresh: ReadonlySet<string>;
  newsCount: number | null;
}

/** The pills the row shows. */
const pills = (badges: SourceBadge[] | null) =>
  (badges ?? []).filter((b) => b.enabled && getSourcePage(b.id)?.entry !== "card");

function names(badges: SourceBadge[]): string {
  const more = badges.length - MINI_NAMES;
  const shown = badges.slice(0, MINI_NAMES).map((b) => b.label);
  return shown.join(", ") + (more > 0 ? ` +${more} more` : "");
}

function Mini({ data }: ViewProps<Data>) {
  const all = pills(data.badges);
  const look = all.filter((b) => b.stale || b.error || b.attention);
  const fresh = all.filter((b) => !look.includes(b) && data.fresh.has(b.id));
  const news = data.newsCount || null; // "0 news stories" says nothing
  return (
    <section className="mini-section" aria-label="Sources">
      <h2 className="mini-title">Sources</h2>
      {look.length > 0 && <p className="mini-line">Needs a look: {names(look)}</p>}
      {fresh.length > 0 && <p className="mini-line">New: {names(fresh)}</p>}
      {news !== null && <p className="mini-line">{news === 1 ? "1 news story" : `${news} news stories`}</p>}
      {look.length === 0 && fresh.length === 0 && news === null && <p className="mini-line">All quiet</p>}
    </section>
  );
}

function Card({ data }: ViewProps<Data>) {
  return <SourcesRow badges={data.badges} fresh={data.fresh} newsCount={data.newsCount} />;
}

export default defineSection<Data>({
  use: () => {
    const badges = useSourceBadges();
    const fresh = useNewSources(
      (badges ?? []).filter((b) => b.enabled && getSourcePage(b.id) !== undefined).map((b) => b.id),
    );
    const { edition, loaded } = useEdition();
    const newsCount = edition?.stories.length ?? null;
    return {
      data: badges !== null || loaded ? { badges, fresh, newsCount } : null,
      relevant: pills(badges).length > 0 || newsCount !== null,
    };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
