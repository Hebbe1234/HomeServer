import { type Backlog, type ErrorFrom, undo } from "./store";

/** The error, added and cancelled lines; `from` limits them to what belongs with one section. */
export function Messages({ backlog, from }: { backlog: Backlog; from?: "add" | "queue" }) {
  const { error, added, cancelled, busy } = backlog;
  const own: ErrorFrom[] = from === "queue" ? ["queue", "fetch"] : ["add"];
  return (
    <>
      {error && (from === undefined || own.includes(error.from)) && (
        <p className="net-error" role="alert">
          {error.text}
        </p>
      )}
      {added && (
        <p className="adm-sub" role="status">
          Added #{added.number} <a href={added.url}>View issue #{added.number}</a>
        </p>
      )}
      {cancelled !== null && from !== "add" && (
        <p className="adm-sub" role="status">
          Cancelled #{cancelled.number}{" "}
          {cancelled.auditId !== undefined && (
            <button className="adm-btn" type="button" disabled={busy} onClick={undo}>
              Undo
            </button>
          )}
        </p>
      )}
    </>
  );
}
