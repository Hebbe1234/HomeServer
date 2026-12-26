# StoryGraph shelf nudge design

**Intent:** a library book picked up should end up on StoryGraph's "currently reading" shelf. Writing to StoryGraph was rejected (no API, cookie replay, wrong-edition risk), so the hub only reminds the owner to add it in the app.

**Goals:** flag loans that are not on any StoryGraph shelf; show the flag on the Library page and as one line on the first page (`/attention`).
**Non-goals:** writing to StoryGraph; a dismiss button (the flag clears at the next StoryGraph sync, every 6 hours).
**Anti-goal:** nagging about old loans or about books the owner already tracks.

**Approaches:** (1) compute the flag in `get_library` and reuse it for both surfaces (chosen: one rule, one place); (2) compute separately in `/attention` (duplicates matching); (3) auto-add to StoryGraph (rejected by the owner).

**Decisions (mine):** a loan is flagged when borrowed within 14 days and no StoryGraph book on any shelf matches its title (case/punctuation ignored, equal before a ":" subtitle, or a 2+ word prefix; so "Dune" does not match "Dune Messiah"). No StoryGraph data at all gives `null` (unknown), never a flag. `/attention` id `storygraph-shelf`, topic `me`, private (dropped in guest mode). Danish library titles versus English StoryGraph titles can give false nudges; accepted, since a nudge is cheap.
