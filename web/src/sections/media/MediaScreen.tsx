// The two Media pages, #/media and #/media/storage: their arrangement, and around it what cannot move.
import { formatAge } from "../../age";
import { placementsIn, useLayoutContext } from "../../hooks/useLayout";
import { MEDIA_HREF, MEDIA_STORAGE_HREF } from "../../route";
import { LayoutPage } from "../LayoutPage";
import { useSectionGuest, useSectionNow } from "../PageData";
import { isFiltering, MediaFilterContext, useFilterState, useMediaFilter } from "./filters";
import { useFilms, useHoldMedia, useMedia, useSeries } from "./library";
import { FILMS_STALE, LIBRARY_STALE } from "./rows";

function Views({ storage }: { storage: boolean }) {
  return (
    <div className="media-chips media-views" role="group" aria-label="View">
      {[
        { label: "Browse", href: MEDIA_HREF, on: !storage },
        { label: "Storage", href: MEDIA_STORAGE_HREF, on: storage },
      ].map((v) => (
        <button
          key={v.label}
          type="button"
          className="media-chip"
          aria-pressed={v.on}
          onClick={() => {
            window.location.hash = v.href;
          }}
        >
          {v.label}
        </button>
      ))}
    </div>
  );
}

function Updated() {
  const { media } = useMedia();
  const now = useSectionNow();
  const age = media?.as_of ? formatAge(media.as_of, now) : null;
  return age ? <p className="source-updated">Updated {age} ago</p> : null;
}

function Failure({ text }: { text: string }) {
  return (
    <p className="source-error" role="alert">
      {text}
    </p>
  );
}

/** What the Media page says above its sections, whatever the owner has placed on it. */
function BrowseNotice() {
  const { loaded, failed, media } = useMedia();
  const { known, guestOn } = useSectionGuest();
  const lists = known && !guestOn;
  const films = useFilms(lists);
  const series = useSeries(lists);
  const filter = useMediaFilter();
  const filmRows = !filter || (!isFiltering(filter) && filter.type !== "series");
  return (
    <>
      {media?.stale && (
        <p className="source-stale" role="status">
          {LIBRARY_STALE}
        </p>
      )}
      <Views storage={false} />
      {failed && <Failure text="Could not reach Media" />}
      {films.failed && <Failure text="Could not load your film lists" />}
      {series.failed && <Failure text="Could not load your series lists" />}
      {loaded && !failed && media === null && (
        <p className="empty">No media yet. The library has not been read from Jellyfin.</p>
      )}
      {films.films?.stale && filmRows && <p className="source-stale">{FILMS_STALE}</p>}
    </>
  );
}

export default function MediaScreen({ view }: { view?: "storage" | undefined }) {
  const { doc } = useLayoutContext();
  // Held here, so that it is all still there after a look at the other view.
  const filter = useFilterState();
  useHoldMedia();
  const storage = view === "storage";
  // Without the finder on the page nothing may hide a row.
  const finder = placementsIn(doc, "media").some((p) => p.section === "media-finder");
  return (
    <div className="media-page">
      <MediaFilterContext.Provider value={!storage && finder ? filter : null}>
        {storage ? (
          <LayoutPage id="media-storage" title="Media" extra={<Updated />} notice={<Views storage />} />
        ) : (
          <LayoutPage id="media" extra={<Updated />} notice={<BrowseNotice />} />
        )}
      </MediaFilterContext.Provider>
    </div>
  );
}
