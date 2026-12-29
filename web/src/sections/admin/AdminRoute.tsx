import { TokenForm } from "../../components/TokenForm";
import { ARRANGE_HREF } from "../../route";
import { useAdminToken } from "../adminToken";
import { LayoutPage } from "../LayoutPage";
import { useSectionGuest } from "../PageData";
import { useIdeas } from "./ideas";

/** The fixed part of the header: nothing without a token. */
function Header() {
  if (useAdminToken().token === null) return null;
  return <Inbox />;
}

/** Asks for the ideas, so it is only drawn when no guest may be looking. */
function InboxCount() {
  const { ideas } = useIdeas();
  return <p className="source-updated">Inbox: {ideas ? ideas.filter((i) => i.status === "inbox").length : 0}</p>;
}

function Inbox() {
  const { guestOn } = useSectionGuest();
  return (
    <>
      {!guestOn && <InboxCount />}
      <a className="adm-btn arr-link" href={ARRANGE_HREF}>
        Arrange pages
      </a>
    </>
  );
}

function Locked() {
  const { notice } = useAdminToken();
  return <TokenForm purpose="manage ideas" notice={notice} onSaved={() => {}} />;
}

/** `#/admin`. */
export default function AdminRoute() {
  return <LayoutPage id="admin" extra={<Header />} locked={<Locked />} />;
}
