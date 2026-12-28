import { type EditionItem, type EditionStory, saveToReadLaterHref } from "../api/edition";
import { SourcePage } from "../components/SourcePage";
import { useEdition } from "../hooks/useEdition";
import { useNow } from "../hooks/useNow";

function SaveLink({ item }: { item: EditionItem }) {
  return (
    <a
      className="edition-save"
      href={saveToReadLaterHref(item)}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`Save to read later: ${item.title}`}
    >
      Save to read later
    </a>
  );
}

/** The headline is the link; other coverage is listed only when its title says something else. */
function Story({ story }: { story: EditionStory }) {
  const lead = story.items.find((item) => item.title === story.headline) ?? story.items[0];
  const others = story.items.filter((item) => item !== lead && item.title !== story.headline);
  return (
    <li className="edition-story">
      <h2 className="edition-headline">
        {lead ? (
          <a href={lead.link} target="_blank" rel="noopener noreferrer">
            {story.headline}
          </a>
        ) : (
          story.headline
        )}
      </h2>
      <p className="edition-outlets">
        {story.outlets.join(", ")} {lead && <SaveLink item={lead} />}
      </p>
      {others.length > 0 && (
        <ul className="edition-items">
          {others.map((item) => (
            <li key={item.link}>
              <a href={item.link} target="_blank" rel="noopener noreferrer">
                {item.title}
              </a>{" "}
              <span className="edition-outlet">{item.outlet}</span> <SaveLink item={item} />
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

/** Today's Edition: a short, finite list of stories that ends with the closing line. */
export default function EditionPage() {
  const now = useNow();
  const { loaded, failed, edition } = useEdition();
  return (
    <SourcePage
      label={edition?.title ?? "The Edition"}
      now={now}
      error={failed}
      empty={loaded && !failed && edition === null}
      emptyText="No edition today. It is off, or not built yet (06:30)."
    >
      {edition && (
        <>
          <ol className="edition-list">
            {edition.stories.map((story) => (
              <Story key={story.headline} story={story} />
            ))}
          </ol>
          <p className="edition-closing">{edition.closing}</p>
        </>
      )}
    </SourcePage>
  );
}
