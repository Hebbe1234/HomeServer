/** "1 run", "3 runs": the count with its noun in the right form. */
export const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;
