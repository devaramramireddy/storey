import { render, screen } from "@testing-library/react";

import App from "./App";

test("shows the product name and a sign-in button when signed out", () => {
  render(<App />);
  expect(screen.getByRole("heading", { name: "Storey" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
});
