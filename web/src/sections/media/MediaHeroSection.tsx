import type { MediaItem } from "../../api/media";
import { MediaHero } from "../../components/media/MediaHero";
import { defineSection, type ViewProps } from "../types";
import { useMediaFilter, isFiltering } from "./filters";
import { useMedia } from "./library";
import { MediaBox } from "./MediaBox";
import { LIBRARY_STALE, Mini, MoreLink, OUT_OF_DATE, Stale } from "./rows";

interface Data {
  hero: MediaItem | null;
  hidden: boolean;
  jellyfinWeb: string | null | undefined;
  stale: boolean;
}

function Hero({ data, short }: { data: Data; short?: boolean }) {
  if (data.hidden || !data.hero) return null;
  return (
    <MediaBox>
      <Stale when={data.stale} text={LIBRARY_STALE} />
      <MediaHero item={data.hero} jellyfinWeb={data.jellyfinWeb} />
      {short && <MoreLink>Open Media</MoreLink>}
    </MediaBox>
  );
}

export default defineSection<Data>({
  use: () => {
    const { media } = useMedia();
    const filter = useMediaFilter();
    const hero = media?.hero ?? null;
    const hidden =
      filter !== null && (isFiltering(filter) || (filter.type !== "all" && hero !== null && hero.kind !== filter.type));
    return {
      data: hidden || hero ? { hero, hidden, jellyfinWeb: media?.jellyfin_web, stale: media?.stale === true } : null,
      relevant: !hidden && hero !== null,
      showWhenAlways: hidden,
    };
  },
  Mini: ({ data: { hero, hidden, stale } }: ViewProps<Data>) =>
    hidden || !hero ? null : (
      <Mini
        title="Featured"
        lines={[
          hero.title,
          [hero.kind === "series" ? "Series" : "Film", hero.year].filter(Boolean).join(" · "),
          stale ? OUT_OF_DATE : null,
        ]}
      />
    ),
  Medium: ({ data }: ViewProps<Data>) => <Hero data={data} short />,
  Full: ({ data }: ViewProps<Data>) => <Hero data={data} />,
});
