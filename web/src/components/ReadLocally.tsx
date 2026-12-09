/** A small "Read locally" link to the offline (Ark) article; nothing when there is no URL. */
export function ReadLocally({ url }: { url: string | null | undefined }) {
  if (!url) return null;
  return (
    <a className="read-locally" href={url} target="_blank" rel="noreferrer">
      Read locally
    </a>
  );
}
