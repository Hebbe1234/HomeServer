import { TokenForm } from "../../components/TokenForm";
import { ARRANGE_HREF } from "../../route";
import { useAdminToken } from "../adminToken";
import { LayoutPage } from "../LayoutPage";
import { useIdeas } from "./ideas";

/** The fixed part of the header: nothing without a token. */
function Header() {
  if (useAdminToken().token === null) return null;
  return <Inbox />;
}

function Inbox() {
  const { ideas } = useIdeas();
  return (
    <>
      <p className="source-updated">Inbox: {ideas ? ideas.filter((i) => i.status === "inbox").length : 0}</p>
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
