import { useIdeas, useMessageHost } from "./ideas";

/** The store's error and status lines; `rank` is the section's place on the Admin page. */
export function Messages({ rank }: { rank: number }) {
  const { error, status } = useIdeas({ watch: false });
  if (!useMessageHost(rank)) return null;
  return (
    <>
      {error && <p className="net-error" role="alert">{error}</p>}
      {status && <p className="adm-sub" role="status">{status}</p>}
    </>
  );
}
