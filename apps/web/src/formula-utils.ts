/** What the user is typing at the cursor: an open [reference or a function name. */
export function tokenAt(
  text: string,
  cursor: number,
): { kind: "ref" | "fn"; query: string; start: number } | null {
  const before = text.slice(0, cursor);
  const open = before.lastIndexOf("[");
  if (open > before.lastIndexOf("]")) {
    return { kind: "ref", query: before.slice(open + 1), start: open };
  }
  const word = /[A-Za-z_]+$/.exec(before);
  if (word && !/[\\]"]$/.test(before.slice(0, word.index))) {
    return { kind: "fn", query: word[0], start: word.index };
  }
  return null;
}

export const formatValue = (v: unknown) =>
  typeof v === "number"
    ? v.toLocaleString("en-US", { maximumFractionDigits: 6 })
    : v === null
      ? "—"
      : String(v);
