import { useMemo, useState } from "react";

import type { MediaItem } from "../api/media";
import { SourcePage } from "../components/SourcePage";
import { MediaDialog } from "../components/media/MediaDialog";
import { MediaFilters, type TypeFilter } from "../components/media/MediaFilters";
import { MediaHero } from "../components/media/MediaHero";
import { MediaRow } from "../components/media/MediaRow";
import { StorageView } from "../components/media/StorageView";
import { useMedia } from "../hooks/useMedia";
import { useNow } from "../hooks/useNow";

/** What is stored on the homebox, laid out like a streaming site. Own route, nothing shared with other pages. */
export default function MediaPage() {
  const now = useNow();
  const { loaded, failed, media } = useMedia();
  const [view, setView] = useState<"browse" | "storage">("browse");
  const [query, setQuery] = useState("");
  const [type, setType] = useState<TypeFilter>("all");
  const [genre, setGenre] = useState<string | null>(null);
  const [open, setOpen] = useState<MediaItem | null>(null);

  const genreNames = useMemo(
    () => [...new Set((media?.items ?? []).flatMap((i) => i.genres))].sort((a, b) => a.localeCompare(b)),
    [media],
  );
  const needle = query.trim().toLowerCase();
  const filtering = needle !== "" || type !== "all" || genre !== null;
  const results = useMemo(
    () =>
      (media?.items ?? []).filter(
        (i) =>
          (needle === "" || i.title.toLowerCase().includes(needle)) &&
          (type === "all" || i.kind === type) &&
          (genre === null || i.genres.includes(genre)),
      ),
    [media, needle, type, genre],
  );

  return (
    <div className="media-page">
      <SourcePage
        label="Media"
        updatedAt={media?.as_of ?? null}
        now={now}
        stale={view === "browse" && media?.stale}
      >
        <div className="media-chips media-views" role="group" aria-label="View">
          {(["browse", "storage"] as const).map((v) => (
            <button key={v} type="button" className="media-chip" aria-pressed={view === v} onClick={() => setView(v)}>
              {v === "browse" ? "Browse" : "Storage"}
            </button>
          ))}
        </div>
        {view === "storage" && <StorageView />}
        {view === "browse" && failed && (
          <p className="source-error" role="alert">
            Could not reach Media
          </p>
        )}
        {view === "browse" && loaded && !failed && media === null && (
          <p className="empty">No media yet. The library has not been read from Jellyfin.</p>
        )}
        {view === "browse" && media && (
          <>
            <MediaFilters
              query={query}
              onQuery={setQuery}
              type={type}
              onType={setType}
              genres={genreNames}
              genre={genre}
              onGenre={setGenre}
            />
            {filtering ? (
              results.length > 0 ? (
                <MediaRow title="Results" items={results} onOpen={setOpen} wrap />
              ) : (
                <p className="empty">Nothing matches these filters.</p>
              )
            ) : (
              <>
                {media.hero && <MediaHero item={media.hero} />}
                <MediaRow title="Recently added" items={media.recent} onOpen={setOpen} />
                {media.genres.map((g) => (
                  <MediaRow key={g.genre} title={g.genre} items={g.items} onOpen={setOpen} />
                ))}
              </>
            )}
          </>
        )}
      </SourcePage>
      {open && <MediaDialog item={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
