import { initHistory, redo, record, undo } from "./history";

test("records, undoes and redoes", () => {
  let h = initHistory(1);
  h = record(h, 2, "a", 0);
  h = record(h, 3, "b", 1000);
  expect(h.present).toBe(3);
  h = undo(h);
  expect(h.present).toBe(2);
  h = undo(h);
  expect(h.present).toBe(1);
  h = undo(h);
  expect(h.present).toBe(1);
  h = redo(h);
  expect(h.present).toBe(2);
});

test("rapid edits with the same key coalesce into one step", () => {
  let h = initHistory("");
  h = record(h, "a", "title", 0);
  h = record(h, "ab", "title", 200);
  h = record(h, "abc", "title", 400);
  expect(h.past).toEqual([""]);
  h = record(h, "abcd", "title", 2000);
  expect(h.past).toEqual(["", "abc"]);
});

test("a new edit clears the redo stack", () => {
  let h = initHistory(1);
  h = record(h, 2, "a", 0);
  h = undo(h);
  h = record(h, 5, "b", 1000);
  expect(h.future).toEqual([]);
});

test("history is capped at 100 steps", () => {
  let h = initHistory(0);
  for (let i = 1; i <= 150; i++) h = record(h, i, `k${i}`, i * 1000);
  expect(h.past.length).toBe(100);
});
