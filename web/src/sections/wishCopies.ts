import { useCopies } from "./home/copies";

const nothing = () => {};

/** A wish added or answered in one section reaches every section that lists wishes. */
export function useWishCopies(refetch: () => void = nothing): () => void {
  return useCopies("wishes", refetch);
}
