import type { DarkLaunches } from "../../api/darkLaunches";
import { DarkLaunchesView } from "../../components/DarkLaunches";
import { useDarkLaunches } from "../../hooks/useDarkLaunches";
import { sectionHref } from "../../route";
import { defineSection, type ViewProps } from "../types";

const MEDIUM_ENTRIES = 3;

const age = (days: number) => (days === 1 ? "1 day" : `${days} days`);
const features = (n: number) => (n === 1 ? "1 feature" : `${n} features`);
const longestFirst = (data: DarkLaunches) => [...data.entries].sort((a, b) => b.dark_days - a.dark_days);

function Mini({ data }: ViewProps<DarkLaunches>) {
  const longest = longestFirst(data)[0];
  return (
    <section className="mini-section" aria-label="Built, not running">
      <h2 className="mini-title">Built, not running</h2>
      <p className="mini-line">{features(data.entries.length)} built, not running</p>
      {longest && (
        <p className="mini-line">
          Longest: {longest.name}, {age(longest.dark_days)}
        </p>
      )}
    </section>
  );
}

function Medium({ data }: ViewProps<DarkLaunches>) {
  return (
    <section className="dark-launches" aria-label="Built, not running">
      <h2 className="sources-heading">Built, not running</h2>
      <ul className="dark-launches-list">
        {longestFirst(data)
          .slice(0, MEDIUM_ENTRIES)
          .map((e) => (
            <li key={e.name}>
              <strong>{e.name}</strong>, dark {age(e.dark_days)}
            </li>
          ))}
      </ul>
      <p>
        <a href={sectionHref("dark-launches")}>All {data.entries.length} with what is missing</a>
      </p>
    </section>
  );
}

function Full({ data }: ViewProps<DarkLaunches>) {
  return <DarkLaunchesView data={data} />;
}

export default defineSection<DarkLaunches>({
  use: () => {
    const data = useDarkLaunches();
    return { data, relevant: (data?.entries.length ?? 0) > 0 };
  },
  Mini,
  Medium,
  Full,
});
