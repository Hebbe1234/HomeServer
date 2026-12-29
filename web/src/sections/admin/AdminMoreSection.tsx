import { defineSection } from "../types";

const LINKS = [
  { href: "#/s/gaps", label: "Data completeness", what: "which days each source collected data" },
  { href: "#/s/standing-orders", label: "Standing orders", what: "everything the hub has promised and whether it is armed" },
  { href: "#/engine", label: "Engine room", what: "a live feed of what the hub is doing, with a lamp per source" },
];

function Full() {
  return (
    <>
      {LINKS.map((l) => (
        <p key={l.href} className="adm-sub">
          <a href={l.href}>{l.label}</a>: {l.what}
        </p>
      ))}
    </>
  );
}

export default defineSection<true>({
  use: () => ({ data: true, relevant: true }),
  Mini: () => (
    <section className="mini-section" aria-label="More admin pages">
      {LINKS.map((l) => (
        <p key={l.href} className="mini-line">
          <a href={l.href}>{l.label}</a>
        </p>
      ))}
    </section>
  ),
  Medium: Full,
  Full,
});
