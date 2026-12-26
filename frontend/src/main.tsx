import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles.css";
import "./design-system.css";

const rootElement = document.getElementById("root");
if (!rootElement) {
  throw new Error("EnvFix frontend root element was not found.");
}

createRoot(rootElement).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
