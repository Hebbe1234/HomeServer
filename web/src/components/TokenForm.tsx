import { useState } from "react";

import { setAdminToken } from "../api/admin";

/** Asks for the admin token and keeps it on this device. `purpose` finishes "Enter the admin token to ...". */
export function TokenForm({ purpose, notice, onSaved }: { purpose: string; notice: string | null; onSaved: () => void }) {
  const [draft, setDraft] = useState("");
  return (
    <form
      className="adm-token"
      onSubmit={(e) => {
        e.preventDefault();
        if (!draft.trim()) return;
        setAdminToken(draft);
        onSaved();
      }}
    >
      <p>{notice ?? `Enter the admin token to ${purpose}. It is kept on this device.`}</p>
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
