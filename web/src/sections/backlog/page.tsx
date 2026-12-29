// What the Backlog page has besides its sections: the token form, the messages and the count.
import { useState } from "react";

import { useAdminToken } from "../adminToken";
import { useSectionGuest } from "../PageData";
import { Messages } from "./messages";
import { useBacklog } from "./store";

export function BacklogLocked() {
  const { notice, save } = useAdminToken();
  const [draft, setDraft] = useState("");
  return (
    <form
      className="adm-token"
      onSubmit={(e) => {
        e.preventDefault();
        if (!draft.trim()) return;
        save(draft);
      }}
    >
      <p>{notice ?? "Enter the admin token to hand the agents a task. It is kept on this device."}</p>
      <label>
        Admin token
        <input className="net-input" type="password" value={draft} onChange={(e) => setDraft(e.target.value)} />
      </label>
      <button className="adm-btn" type="submit">
        Save token
      </button>
    </form>
  );
}

function Count() {
  return <p className="source-updated">Queue: {useBacklog().tasks?.length ?? 0}</p>;
}

function PageMessages() {
  return <Messages backlog={useBacklog()} />;
}

/** Nothing while a guest may be looking. */
export function QueueCount() {
  const { guestOn } = useSectionGuest();
  return useAdminToken().token === null || guestOn ? null : <Count />;
}

export function BacklogMessages() {
  return useAdminToken().token === null ? null : <PageMessages />;
}
