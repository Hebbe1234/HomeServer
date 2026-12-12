import { TOPICS } from "../pages/topics";
import { MEDIA_HREF, topicHref } from "../route";

/** Links from the Day screen to the four topic pages and the media page. */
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
        <li>
          <a className="topic-link" href={MEDIA_HREF}>
            Media
          </a>
        </li>
      </ul>
    </nav>
  );
}
