# Movable sections: arrange every page by drag and drop

Date: 2026-12-29. Status: draft for owner approval.

"Owner" marks what the owner asked for. "Call" marks a decision made for the owner, who asked for
"what you think would be the best for me"; each one can be overruled.

## Intent and why

The owner has to ask for a code change every time a section should sit on another page (latest example:
the weekly shipped log from Today & home to Dev). The owner wants to do this themselves.

## Goals

- Owner: an admin page where sections are dragged between pages.
- Owner: sections can go into the home page's sidebar as well as its main column.
- Owner: every section has a mini view (sidebar, the important bits) and a medium view (home page).
- Owner: new pages can be created and show up as button links on the home page.
- Owner: every section is movable, without exception by type or page.

## Non-goals

- Changing what a section computes. Different layouts per device. Free pixel placement or resizing.
- Editing what a mini or medium view contains from the admin page.

## Anti-goals

- A home page that becomes slow again (it was slimmed down on 2026-12-11 for that reason).
- A private section becoming visible to guests because it was moved.
- An arrangement that locks the owner out of the admin page.
- A section that silently disappears from every page.

## Constraints

- React pages in `web/`, FastAPI and Postgres behind them. The owner's phone runs Chrome 83: dragging must
  work by touch there, and newer web APIs need a polyfill.
- Today `App.tsx`, the four topic pages and every other page hardcode their sections, and the page usually
  loads the data. `App.firstPage.test.tsx` limits what the home page may request.
- Hourly agents also change these pages, so work lands in small PRs on current master.

## Approaches considered

1. **One list of sections in code, arrangement saved on the hub (chosen).** Each section becomes
   self-contained and pages just draw what the arrangement says. Covers every section and keeps today's
   look. Most of the work is converting sections.
2. **Keep the pages, add move rules for the existing cards.** Quick, but only the roughly 30 home and topic
   cards could move, which fails "every section".
3. **The hub describes sections as data and one generic renderer draws them.** Mini views come almost free,
   but interactive sections (timeline, packing list, budget) would need rewriting and lose their look.

The owner delegated this choice.

## Design

### Sections
- One registry entry per section: id, name, one-line description, private or public, default place, and
  three views: mini, medium, full. The type requires all three, so a section cannot ship without them.
- Each section loads its own data, and its code loads only when it is on the page. Sections using the same
  hub data share one request.
- Mini: at most three short lines with the most important facts, readable in the sidebar. Written per
  section, not cropped from a larger view. Tapping it opens the full view.
- Medium: fits the home column without dominating it. Full: everything the section shows today. When a
  section is already small, medium and full may be the same.
- `#/x/<section id>` shows any section alone in full, so a mini always has somewhere to open.

### Placement
- Call: a section may be in several places at once. Dragging moves it; "Also show on..." adds a copy.
  At most one copy per area.
- The place decides the view: home sidebar = mini, home main column = medium, any other page = full.
- Call: sections that appear only when relevant keep doing so. Each placement has a "Always show" switch;
  when on, an empty section shows a quiet "Nothing right now". For the shipped log on Dev this means it can
  be there all week instead of only Sunday and Monday.
- Call: the "More" folding of rarely used cards never hides a section the owner placed by hand.
- Removing the last copy puts the section in a visible "Not shown" tray.

### Arrange page (`#/admin/arrange`, linked from Admin)

    Arrange                                  [Undo] [+ New page]
    Home: sidebar      Home: main         Dev               Not shown
    ----------------   ----------------   ---------------   -----------
    = Weather          = Daily brief      = Counts          = Box pet
    = Prices           = Timeline         = Shipped log
    = Library          = Page buttons     = Claude usage

- Every page is a column; home has two. A search box finds a section by name and shows where it is.
- Columns list names, not live content, with a lock on private ones. Tapping one previews its three views.
- Every item also has a "Move to..." menu, for the phone and keyboard.
- Changes save at once. Undo steps back through saved arrangements; "Reset this page" restores its default.
- Saving needs the admin token, like other Admin actions.

### Pages
- Every existing page becomes an arrangement of sections and keeps its address.
- A new page has a name and gets an address and a home button. It can be renamed, reordered, hidden from
  the buttons or deleted; its sections with no other place go to "Not shown". Built-in pages can be hidden
  from the buttons but not deleted.
- The page buttons are themselves a movable section.

### Not movable (call)
Page furniture rather than sections: page title and back link, the warning banners (hub unreachable, breaking
news, server health), the papercut button, and a fixed Admin link on the home page so nobody is locked out.
Everything else, including clock, weather, timeline, search and brief, is a section. Day navigation belongs
to the timeline and moves with it.

### Special cases
- Private sections stay hidden in guest mode wherever they are, and while guest status is unknown. A page
  whose sections are all private loses its button for guests.
- Sections needing the admin token show an "Unlock in Admin" line on a device without it.
- Sections about one chosen thing, such as a person, ask which one when placed outside their own page.

### Storage
- One arrangement for all devices, saved in Postgres as a versioned document with recent versions for undo.
  A save based on an outdated version is refused and the page reloads the current one.
- The default arrangement in code equals today's site, so nothing moves until the owner moves it.
- Sections and pages the saved arrangement does not know (new releases) appear in their default place.
  Ids that no longer exist are ignored.
- Open screens pick up a change within a minute. If the hub cannot be reached, the last known arrangement
  on that device is used, then the default.

### Speed
- Home draws at once and each section fills in by itself; a slow or failing one affects only itself.
  Sections far below the visible part wait until scrolled near.
- The request limit test stays for the default arrangement. A second test proves that a section not placed
  on home requests nothing there.

## Stages, each usable on its own

1. Sections, storage, Arrange page, new pages; home, the four topic pages, Dev and the shipped log converted.
2. Admin panels, Backlog, Inbox, Access, Night shift, Engine room, Parcels, Meals, Media.
3. Library, YNAB, Trips, Network, Weather, What's on, Goals, Instapaper, Notes, Data completeness, Standing
   orders, Books, Edition, Triage, Person.

Until its stage lands, a page is shown in Arrange as "not movable yet". The work is done when none are left;
a test then fails if a page contains a section that is not in the registry.

## Testing

- Each section in all three views, with data, without data and failing; guest mode in every area.
- Arrangement rules: unknown, new and removed sections, conflicts, undo, page deletion.
- Real browser: dragging by mouse and touch, the "Move to..." menu, home on tablet and phone sizes.
- The owner's phone: the drag code is checked against Chrome 83 before the Arrange page is built on it.

## Left to the builder

Drag library or own code (subject to the Chrome 83 check), table layout, visual details within the current
paper-light look, and the wording of each mini view.
