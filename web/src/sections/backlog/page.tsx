// What the Backlog page has besides its sections: the token form, the messages and the count.
import { useState } from "react";

import { useAdminToken } from "../adminToken";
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

export function QueueCount() {
  return useAdminToken().token === null ? null : <Count />;
}

export function BacklogMessages() {
  return useAdminToken().token === null ? null : <PageMessages />;
}
