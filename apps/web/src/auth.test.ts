import { safeReturnTo, shouldTrySilent, SILENT_KEY, silentSucceeded } from "./auth";

class MemoryStorage {
  data = new Map<string, string>();
  removeItem(k: string) {
    this.data.delete(k);
  }
  getItem(k: string) {
    return this.data.get(k) ?? null;
  }
  setItem(k: string, v: string) {
    this.data.set(k, v);
  }
}

test("silent sign-in is tried once per five minutes per tab", () => {
  const storage = new MemoryStorage();
  expect(shouldTrySilent(storage, 1_000_000)).toBe(true);
  expect(storage.getItem(SILENT_KEY)).toBe("1000000");
  expect(shouldTrySilent(storage, 1_000_000 + 60_000)).toBe(false);
  expect(shouldTrySilent(storage, 1_000_000 + 5 * 60_000 + 1)).toBe(true);
});

test("silent sign-in is skipped when storage is unavailable", () => {
  const broken = {
    getItem: () => {
      throw new Error("blocked");
    },
    setItem: () => {
      throw new Error("blocked");
    },
  };
  expect(shouldTrySilent(broken, 1)).toBe(false);
});

test("only same-origin paths are used to return after sign-in", () => {
  expect(safeReturnTo("/w/x/dashboards/y")).toBe("/w/x/dashboards/y");
  expect(safeReturnTo("/w/x?tab=1#a")).toBe("/w/x?tab=1#a");
  expect(safeReturnTo("https://evil.example/")).toBe("/");
  expect(safeReturnTo("//evil.example/")).toBe("/");
  expect(safeReturnTo("/\\evil.example")).toBe("/");
  expect(safeReturnTo("/callback")).toBe("/");
  expect(safeReturnTo(undefined)).toBe("/");
  expect(safeReturnTo(42)).toBe("/");
});

test("a successful sign-in allows the next reload to restore silently", () => {
  const storage = new MemoryStorage();
  expect(shouldTrySilent(storage, 1_000)).toBe(true); // failed before signing up
  silentSucceeded(storage);
  expect(shouldTrySilent(storage, 2_000)).toBe(true);
});
