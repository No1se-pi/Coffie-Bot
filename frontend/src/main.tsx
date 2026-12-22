import { RenderBoundary } from "./components/Diagnostics";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { initializeStoredTheme } from "./theme";
import "./styles.css";

import { launchData } from "./platform";
initializeStoredTheme();

function boot() {
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <RenderBoundary>
        <App />
      </RenderBoundary>
    </StrictMode>,
  );
}
// Only Telegram launch parameters justify loading the external SDK.
if (launchData() && !window.Telegram?.WebApp) {
  const sdk = document.createElement("script");
  sdk.src = "https://telegram.org/js/telegram-web-app.js?63";
  let started = false;
  function ready() {
    if (!started) {
      started = true;
      boot();
    }
  }
  sdk.onload = sdk.onerror = ready;
  setTimeout(ready, 4500);
  document.head.append(sdk);
} else boot();
if (import.meta.env.PROD && "serviceWorker" in navigator)
  void navigator.serviceWorker
    .register("/sw.js")
    .catch(() => console.warn("PWA unavailable"));
