import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles/base.css";
import "./styles/layout.css";
import "./styles/civic.css";
import "./styles/scrolly.css";
import "./styles/explore.css";
import "./styles/record.css";
import "./styles/payments.css";
import "./styles/pager.css";
import "./styles/budget-lines.css";
import "./styles/analytics.css";
import "./styles/graph.css";
import "./styles/map.css";
import "./styles/dossier.css";
import "./styles/method.css";
import { applyTheme, resolveInitialTheme } from "./theme";

applyTheme(resolveInitialTheme());

const root = document.getElementById("root");
if (!root) {
  throw new Error("Root element #root not found");
}

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
