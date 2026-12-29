import { SearchBox } from "../../components/SearchBox";
import { defineSection } from "../types";

function Mini() {
  return (
    <section className="mini-section">
      <h2 className="mini-title">Search</h2>
      <SearchBox />
    </section>
  );
}

function Card() {
  return <SearchBox />;
}

export default defineSection<true>({
  use: () => ({ data: true, relevant: true }),
  Mini,
  Medium: Card,
  Full: Card,
});
