/** Cuts at a word so that a mini line stays short. */
export function cut(text: string, max: number): string {
  if (text.length <= max) return text;
  const head = text.slice(0, max + 1);
  const space = head.lastIndexOf(" ");
  return head.slice(0, space > 0 ? space : max).replace(/[\s,.;:]+$/, "") + "…";
}
