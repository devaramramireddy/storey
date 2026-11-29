import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

import App from "./App";
import "./index.css";

const apiBaseUrl = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

const root = document.getElementById("root");
if (!root) throw new Error("Root element #root not found");

createRoot(root).render(
  <StrictMode>
    <BrowserRouter>
      <App apiBaseUrl={apiBaseUrl} />
    </BrowserRouter>
  </StrictMode>,
);
