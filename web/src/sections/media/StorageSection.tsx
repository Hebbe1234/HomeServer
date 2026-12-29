import type { MediaStorage } from "../../api/mediaStorage";
import { Disk, formatSize, picks, StorageView } from "../../components/media/StorageView";
import { MEDIA_STORAGE_HREF } from "../../route";
import { defineSection, type ViewProps } from "../types";
import { storageStore, type Loaded } from "./library";
import { MediaBox } from "./MediaBox";
import { Mini, MoreLink, plural } from "./rows";

type Data = Loaded<MediaStorage | null>;

const FAILED = "Could not load the sizes.";
const UNREAD = "The sizes have not been read from Jellyfin yet.";
const STALE = "These sizes are out of date.";

function Short({ data: { failed, value } }: ViewProps<Data>) {
  return (
    <MediaBox>
      {failed ? (
        <p className="source-error" role="alert">
          {FAILED}
        </p>
      ) : !value ? (
        <p className="empty">{UNREAD}</p>
      ) : (
        <>
          {value.stale && <p className="source-stale">{STALE}</p>}
          <Disk storage={value} />
          <MoreLink href={MEDIA_STORAGE_HREF}>See each title in Media storage</MoreLink>
        </>
      )}
    </MediaBox>
  );
}

function MiniStorage({ data: { failed, value } }: ViewProps<Data>) {
  if (failed || !value) return <Mini title="Storage" lines={[failed ? FAILED : "Sizes not read yet"]} />;
  const { disk, movies_bytes: movies, series_bytes: series, items } = value;
  const marked = picks(items).length;
  return (
    <Mini
      title="Storage"
      lines={[
        disk
          ? `${formatSize(disk.free_bytes)} free of ${formatSize(disk.total_bytes)}`
          : `${formatSize(movies + series)} of movies and series`,
        marked > 0 ? `${plural(marked, "item")} marked for deletion` : null,
        value.stale ? STALE : null,
      ]}
    />
  );
}

export default defineSection<Data>({
  use: () => {
    const state = storageStore.use();
    return { data: state.loaded ? state : null, relevant: state.loaded };
  },
  Mini: MiniStorage,
  Medium: Short,
  Full: () => (
    <MediaBox>
      <StorageView />
    </MediaBox>
  ),
});
