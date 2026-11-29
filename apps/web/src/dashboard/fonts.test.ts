import { loadFont } from "./theme";

test("fonts are self-hosted, never fetched from Google", async () => {
  await loadFont({ palette: "storey", mode: "light", font: "inter" });
  expect(document.querySelector('link[href*="googleapis"]')).toBeNull();
});
