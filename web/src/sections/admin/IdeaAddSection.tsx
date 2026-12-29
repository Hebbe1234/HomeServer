import { useRef, useState } from "react";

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
  const [sending, setSending] = useState(false);
  const busy = useRef(false); // set at once: a double tap must not file two issues
  return (
    <form
      className="adm-add"
      onSubmit={(e) => {
        e.preventDefault();
        if (!title.trim() || busy.current) return;
        busy.current = true;
        setSending(true);
        const settled = () => {
          busy.current = false;
          setSending(false);
        };
        addIdea({ title: title.trim(), body, auto_breakdown: auto }).then(() => {
          settled();
          setTitle("");
          setBody("");
          setAuto(false);
          onDone();
        }, (err: unknown) => {
          settled();
          onError(message(err));
        });
      }}
    >
      <input className="net-input" aria-label="New idea title" placeholder="New idea" value={title} onChange={(e) => setTitle(e.target.value)} />
      <textarea className="net-input" aria-label="New idea details" placeholder="Details (optional)" value={body} onChange={(e) => setBody(e.target.value)} />
      <label className="adm-check">
        <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> Auto-breakdown
      </label>
      <button className="adm-btn" type="submit" disabled={sending}>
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
