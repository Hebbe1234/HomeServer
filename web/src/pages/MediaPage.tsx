import { SourcePage } from "../components/SourcePage";
import { MediaHero } from "../components/media/MediaHero";
import { MediaRow } from "../components/media/MediaRow";
import { useMedia } from "../hooks/useMedia";
import { useNow } from "../hooks/useNow";

/** What is stored on the homebox, laid out like a streaming site. Own route, nothing shared with other pages. */
export default function MediaPage() {
  const now = useNow();
  const { loaded, failed, media } = useMedia();
  return (
    <div className="media-page">
      <SourcePage
        label="Media"
        updatedAt={media?.as_of ?? null}
        now={now}
        stale={media?.stale}
        error={failed}
        empty={loaded && !failed && media === null}
        emptyText="No media yet. The library has not been read from Jellyfin."
      >
        {media && (
          <>
            {media.hero && <MediaHero item={media.hero} />}
            <MediaRow title="Recently added" items={media.recent} />
            {media.genres.map((g) => (
              <MediaRow key={g.genre} title={g.genre} items={g.items} />
            ))}
          </>
        )}
      </SourcePage>
    </div>
  );
}
