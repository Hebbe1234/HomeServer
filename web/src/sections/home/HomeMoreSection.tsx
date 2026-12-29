import { MEALS_HREF, SHIPPED_HREF } from "../../route";
import { defineSection } from "../types";

function Links() {
  return (
    <nav className="topic-more" aria-label="More on this page">
      <a className="topic-more-link" href={MEALS_HREF}>
        Meal plan
      </a>
      <a className="topic-more-link" href={SHIPPED_HREF}>
        Shipped log
      </a>
    </nav>
  );
}

export default defineSection<true>({
  use: () => ({ data: true, relevant: true }),
  Mini: () => (
    <section className="mini-section" aria-label="Meal plan and shipped log">
      <h2 className="mini-title">More</h2>
      <Links />
    </section>
  ),
  Medium: Links,
  Full: Links,
});
