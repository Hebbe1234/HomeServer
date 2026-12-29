import { fetchLibrary, type Library } from "../../api/library";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useCopies } from "../home/copies";
import { shared } from "../shared";

export const LIBRARY_POLL_MS = 10 * 60_000; // the hub itself only refreshes the library slowly

const request = shared<Library>(() => fetchLibrary());

/** What the loan copies share: a renewal in one makes every list load again. */
export const LIBRARY_LOANS_ID = "library-loans";

export const useLibraryOutcome = request.useOutcome;
/** The shared request, for a section that only reads. */
export const libraryRequest = request.load;

/** The library status (null until the hub first answers), and a function to call after a renewal. */
export function useLibraryPage(): { library: Library | null; changed: () => void } {
  const { value, refetch } = usePolledWithRefetch(request.load, LIBRARY_POLL_MS);
  const tell = useCopies(LIBRARY_LOANS_ID, refetch);
  const changed = () => {
    request.forget();
    tell();
  };
  return { library: value, changed };
}
