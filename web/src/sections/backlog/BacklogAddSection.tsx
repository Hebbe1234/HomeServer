import { useState } from "react";

import { Fold } from "../../components/Fold";
import { BACKLOG_HREF } from "../../route";
import { usePageArea } from "../PageData";
import { defineSection } from "../types";
import { Messages } from "./messages";
import { add, useBacklog } from "./store";

function AddTaskForm() {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [needsMe, setNeedsMe] = useState(false);
  const [sending, setSending] = useState(false);
  return (
    <form
      className="adm-add"
      onSubmit={(e) => {
        e.preventDefault();
        setSending(true);
        void add({ title, body, needs_human: needsMe }).then((ok) => {
          setSending(false);
          if (!ok) return;
          setTitle("");
          setBody("");
          setNeedsMe(false);
        });
      }}
    >
      <input className="net-input" aria-label="Task title" placeholder="New task" value={title} onChange={(e) => setTitle(e.target.value)} />
      <textarea className="net-input" aria-label="Task details" placeholder="Details (optional)" value={body} onChange={(e) => setBody(e.target.value)} />
      <label className="adm-check">
        <input type="checkbox" checked={needsMe} onChange={(e) => setNeedsMe(e.target.checked)} /> Needs me
      </label>
      <button className="adm-btn" type="submit" disabled={sending}>
        Add task
      </button>
    </form>
  );
}

function Full() {
  const backlog = useBacklog();
  // On its own page the messages are above the sections.
  const own = usePageArea() === "backlog";
  return (
    <>
      {!own && <Messages backlog={backlog} from="add" />}
      <Fold title="Add task">
        <AddTaskForm />
      </Fold>
    </>
  );
}

function Mini() {
  return (
    <section className="mini-section" aria-label="Add a task">
      <h2 className="mini-title">Add a task</h2>
      <p className="mini-line">Hand the agents a task</p>
      <a className="mini-open" href={BACKLOG_HREF}>
        Add a task
      </a>
    </section>
  );
}

export default defineSection<true>({
  use: () => ({ data: true, relevant: true }),
  Mini,
  Medium: Full,
  Full,
});
