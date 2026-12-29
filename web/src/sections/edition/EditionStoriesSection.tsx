import { type Edition, type EditionItem, type EditionStory, saveToReadLaterHref } from "../../api/edition";
import { usePolled } from "../../hooks/usePolled";
import { defineSection, type ViewProps } from "../types";
import { EDITION_POLL_MS, editionRequest } from "./useEditionPage";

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
      <h3 className="edition-headline">
        {lead ? (
          <a href={lead.link} target="_blank" rel="noopener noreferrer">
            {story.headline}
          </a>
        ) : (
          story.headline
        )}
      </h3>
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
function Full({ data }: ViewProps<Edition>) {
  return (
    <>
      <h2 className="edition-title">{data.title}</h2>
      <ol className="edition-list">
        {data.stories.map((story) => (
          <Story key={story.headline} story={story} />
        ))}
      </ol>
      <p className="edition-closing">{data.closing}</p>
    </>
  );
}

function Mini({ data }: ViewProps<Edition>) {
  const first = data.stories[0];
  return (
    <section className="mini-section" aria-label="The Edition">
      <h2 className="mini-title">{data.title}</h2>
      <p className="mini-line">{data.stories.length === 1 ? "1 story" : `${data.stories.length} stories`}</p>
      {first && <p className="mini-line">{first.headline}</p>}
    </section>
  );
}

export default defineSection<Edition>({
  use: () => {
    const edition = usePolled(editionRequest, EDITION_POLL_MS)?.edition ?? null;
    return { data: edition, relevant: edition !== null && edition.stories.length > 0 };
  },
  Mini,
  Medium: Full,
  Full,
});
