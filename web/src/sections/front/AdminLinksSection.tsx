import { addWish } from "../../api/coolingOff";
import { AdminLink } from "../../components/AdminLink";
import { WishAdd } from "../../components/WishAdd";
import { useAdminInbox } from "../../hooks/useAdminInbox";
import { ACCESS_HREF, ADMIN_HREF, BACKLOG_HREF, INBOX_HREF } from "../../route";
import { defineSection } from "../types";

/** Only adds wishes; the lists that show them load on their own pages. */
const nothingToReload = () => {};

function Mini() {
  // Here and not in use(): the card of the other views asks for the count itself.
  const inbox = useAdminInbox();
  return (
    <section className="mini-section" aria-label="Admin">
      <h2 className="mini-title">Admin</h2>
      <p className="mini-line">
        <a href={ADMIN_HREF}>Admin</a> · <a href={INBOX_HREF}>{inbox ? `Inbox (${inbox})` : "Inbox"}</a> ·{" "}
        <a href={BACKLOG_HREF}>Backlog</a> · <a href={ACCESS_HREF}>Access</a>
      </p>
    </section>
  );
}

function Card() {
  return (
    <AdminLink>
      <WishAdd add={addWish} onAdded={nothingToReload} />
    </AdminLink>
  );
}

export default defineSection<true>({
  use: () => ({ data: true, relevant: true }),
  Mini,
  Medium: Card,
  Full: Card,
});
