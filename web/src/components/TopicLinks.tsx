import { TOPICS } from "../pages/topics";
import { topicHref } from "../route";

/** Links from the Day screen to the four topic pages. */
export function TopicLinks() {
  return (
    <nav className="topic-links" aria-label="Topics">
      <ul className="topic-links-list">
        {TOPICS.map((t) => (
          <li key={t.id}>
            <a className="topic-link" href={topicHref(t.id)}>
              {t.label}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}
