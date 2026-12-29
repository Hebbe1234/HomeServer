import { useState } from "react";

import { addIdea } from "../../api/admin";
import { Fold } from "../../components/Fold";
import { sectionHref } from "../../route";
import { defineSection } from "../types";
import { message, refresh, setError, useIdeas } from "./ideas";
import { Messages } from "./Messages";

function AddForm({ onDone, onError }: { onDone: () => void; onError: (m: string) => void }) {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [auto, setAuto] = useState(false);
  return (
    <form
      className="adm-add"
      onSubmit={(e) => {
        e.preventDefault();
        if (!title.trim()) return;
        addIdea({ title: title.trim(), body, auto_breakdown: auto }).then(() => {
          setTitle("");
          setBody("");
          setAuto(false);
          onDone();
        }, (err: unknown) => onError(message(err)));
      }}
    >
      <input className="net-input" aria-label="New idea title" placeholder="New idea" value={title} onChange={(e) => setTitle(e.target.value)} />
      <textarea className="net-input" aria-label="New idea details" placeholder="Details (optional)" value={body} onChange={(e) => setBody(e.target.value)} />
      <label className="adm-check">
        <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> Auto-breakdown
      </label>
      <button className="adm-btn" type="submit">
        Add idea
      </button>
    </form>
  );
}

function Full() {
  return (
    <>
      <Messages rank={2} />
      <Fold title="Add idea">
        <AddForm onDone={refresh} onError={setError} />
      </Fold>
    </>
  );
}

export default defineSection<true>({
  use: () => {
    useIdeas({ watch: false }); // keeps the store while the form is on screen; it needs no list
    return { data: true, relevant: true };
  },
  Mini: () => (
    <section className="mini-section" aria-label="Add idea">
      <h2 className="mini-title">Add idea</h2>
      <p className="mini-line">
        <a href={sectionHref("idea-add")}>Write a new idea</a>
      </p>
    </section>
  ),
  Medium: Full,
  Full,
});
