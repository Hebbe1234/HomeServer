import { saveToReadLaterHref } from "../api/edition";
import { SourcePage } from "../components/SourcePage";
import { useEdition } from "../hooks/useEdition";
import { useNow } from "../hooks/useNow";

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
              <li key={story.headline} className="edition-story">
                <h2 className="edition-headline">{story.headline}</h2>
                <p className="edition-outlets">{story.outlets.join(", ")}</p>
                <ul className="edition-items">
                  {story.items.map((item) => (
                    <li key={item.link}>
                      <a href={item.link} target="_blank" rel="noopener noreferrer">
                        {item.title}
                      </a>{" "}
                      <span className="edition-outlet">{item.outlet}</span>{" "}
                      <a
                        className="edition-save"
                        href={saveToReadLaterHref(item)}
                        target="_blank"
                        rel="noopener noreferrer"
                        aria-label={`Save to read later: ${item.title}`}
                      >
                        Save to read later
                      </a>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ol>
          <p className="edition-closing">{edition.closing}</p>
        </>
      )}
    </SourcePage>
  );
}
