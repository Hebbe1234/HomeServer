import { createContext } from "react";

/** True where one section is the whole page (`#/x/<id>`): a link there must not land on a closed fold. */
export const FoldsStartOpen = createContext(false);
