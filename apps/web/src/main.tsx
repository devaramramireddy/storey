import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

import App from "./App";
import { OidcAuthClient } from "./auth";
import "./index.css";

const auth = new OidcAuthClient({
  issuer: import.meta.env.VITE_OIDC_ISSUER ?? "http://localhost:8080/realms/storey",
  clientId: import.meta.env.VITE_OIDC_CLIENT_ID ?? "storey-web",
  appUrl: window.location.origin,
});
const apiBaseUrl = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

const root = document.getElementById("root");
if (!root) throw new Error("Root element #root not found");

createRoot(root).render(
  <StrictMode>
    <BrowserRouter>
      <App auth={auth} apiBaseUrl={apiBaseUrl} />
    </BrowserRouter>
  </StrictMode>,
);
