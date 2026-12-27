import { personHref } from "../route";

/** A name that opens that person's card. */
export function PersonLink({
  name,
  className,
}: {
  name: string;
  className?: string;
}) {
  return (
    <a
      className={className ? `person-link ${className}` : "person-link"}
      href={personHref(name)}
    >
      {name}
    </a>
  );
}
