import { useCardEvents } from "../hooks/useCardEvents";
import { LayoutPage } from "../sections/LayoutPage";
import { PersonNotice } from "../sections/person/PersonNotice";
import { PersonSubject, usePersonCard } from "../sections/person/subject";
import { createElement } from "react";

function Body({ name }: { name: string }) {
  const { card } = usePersonCard(name);
  return createElement(LayoutPage, { id: "person", title: card?.name ?? name, notice: createElement(PersonNotice) });
}

/** Everything the hub knows about one person: the sections of the Person page, about this person. */
export default function PersonPage({ name }: { name: string }) {
  const { ref } = useCardEvents("person");
  return (
    <PersonSubject name={name}>
      <div className="person-page" ref={ref as (el: HTMLDivElement | null) => void}>
        <Body name={name} />
      </div>
    </PersonSubject>
  );
}
