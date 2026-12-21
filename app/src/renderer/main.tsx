import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../design-system/tokens.css";
import "../design-system/bundle.css";
import "./app.css";
import "../i18n";
import { App } from "./App";
import { createDevBridge } from "./devBridge";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/* Ohne Electron (npm run web) fehlt die Preload-Brücke: dann der Browser-Ersatz. */}
    <App bridge={window.songbridge ?? createDevBridge()} />
  </StrictMode>,
);
