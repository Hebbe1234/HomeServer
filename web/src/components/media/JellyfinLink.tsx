/** "Watch on Jellyfin" for a library title; nothing when the hub has no Jellyfin address. */
export function JellyfinLink({ web, id }: { web: string | null | undefined; id: string }) {
  if (!web) return null;
  return (
    <p className="media-dialog-actions">
      <a className="media-chip" href={web + encodeURIComponent(id)} target="_blank" rel="noreferrer">
        Watch on Jellyfin
      </a>
    </p>
  );
}
