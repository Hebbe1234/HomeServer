import type { Library } from "../../api/library";
import { LibraryNote } from "../../components/LibraryNote";
import { useLibraryPage } from "../library/useLibraryPage";
import { sourceHref } from "../../route";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  library: Library;
  now: Date;
}

function Card({ data }: ViewProps<Data>) {
  return <LibraryNote library={data.library} now={data.now} />;
}

function Full(props: ViewProps<Data>) {
  return (
    <>
      <Card {...props} />
      <a className="mini-open" href={sourceHref("library")}>
        Library page
      </a>
    </>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const { library } = useLibraryPage();
    return { data: library ? { library, now } : null, relevant: true };
  },
  Mini: Card,
  Medium: Card,
  Full,
});
