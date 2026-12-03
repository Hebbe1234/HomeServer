import { useAdminInbox } from "../hooks/useAdminInbox";
import { ACCESS_HREF, ADMIN_HREF, BACKLOG_HREF, INBOX_HREF } from "../route";

/** Nav entry to the admin page, with the inbox count once a token is set. */
export function AdminLink() {
  const inbox = useAdminInbox();
  return (
    <nav className="sources-row" aria-label="Admin">
      <ul className="sources-pills">
        <li>
          <a className="source-pill" href={ADMIN_HREF}>
            Admin
            {inbox !== null && inbox > 0 && (
              <>
                {" "}
                <span className="source-pill-count" aria-label={`${inbox} in inbox`}>
                  {inbox}
                </span>
              </>
            )}
          </a>
        </li>
        <li>
          <a className="source-pill" href={INBOX_HREF}>
            Inbox
          </a>
        </li>
        <li>
          <a className="source-pill" href={BACKLOG_HREF}>
            Backlog
          </a>
        </li>
        <li>
          <a className="source-pill" href={ACCESS_HREF}>
            Access
          </a>
        </li>
      </ul>
    </nav>
  );
}
