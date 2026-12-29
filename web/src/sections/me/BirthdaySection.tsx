import type { Birthday } from "../../api/birthdays";
import { BirthdayNote, dayLabel } from "../../components/BirthdayNote";
import { useBirthdays } from "../../hooks/useBirthdays";
import { sectionHref } from "../../route";
import { defineSection, type ViewProps } from "../types";

const MEDIUM_ROWS = 5;

function Mini({ data }: ViewProps<Birthday[]>) {
  return (
    <section className="mini-section" aria-label="Birthdays">
      <h2 className="mini-title">Birthdays</h2>
      {data.slice(0, 2).map((b) => (
        <p key={`${b.name}-${b.date}`} className="mini-line">
          {b.name} {dayLabel(b.days_until)}
          {b.turning !== null && `, turns ${b.turning}`}
        </p>
      ))}
      {data.length > 2 && <p className="mini-line">+{data.length - 2} more</p>}
    </section>
  );
}

function Medium({ data }: ViewProps<Birthday[]>) {
  const more = data.length - MEDIUM_ROWS;
  return (
    <>
      <BirthdayNote birthdays={data.slice(0, MEDIUM_ROWS)} />
      {more > 0 && <a href={sectionHref("birthday")}>+{more} more birthdays</a>}
    </>
  );
}

export default defineSection<Birthday[]>({
  use: () => {
    const birthdays = useBirthdays();
    return {
      data: birthdays,
      relevant: birthdays !== null && birthdays.length > 0,
      urgent: birthdays?.some((b) => b.days_until <= 1) === true,
    };
  },
  Mini,
  Medium,
  Full: ({ data }) => <BirthdayNote birthdays={data} />,
});
