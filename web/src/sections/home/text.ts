/** "A, B +2 more" */
export function some(names: string[], max: number): string {
  const more = names.length - max;
  return `${names.slice(0, max).join(", ")}${more > 0 ? ` +${more} more` : ""}`;
}
