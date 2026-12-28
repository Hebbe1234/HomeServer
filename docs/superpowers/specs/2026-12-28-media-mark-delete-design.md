# Mark and delete in Media → Storage

Intent: free disk space by removing films and series the owner picks.

Approaches: (1) mark several, then delete together after one confirmation (chosen by the owner);
(2) delete one at a time (slow for a clean-up); (3) auto-delete after a grace period (files vanish
without a final click).

- Whole films and series, or single seasons (added the same day): a season is unmonitored in
  Sonarr, then its episode files are deleted.
- Marks are stored on the hub (`media_mark`), so they can be collected over time.
- Delete asks once, then removes only the listed titles that are still marked.
- Each title is matched live to Radarr/Sonarr by TMDB/TVDB/IMDb id, never by name; anything that
  does not match exactly one entry is left alone and reported.
- Deletion is permanent. A deleted series leaves Sonarr, so no new episodes download.
