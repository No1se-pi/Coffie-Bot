import { useState, useEffect } from "react";
import { environment } from "./platform";
type Prompt = Event & { prompt: () => Promise<void> };
let deferred: Prompt | null = null;
window.addEventListener("beforeinstallprompt", (event) => {
  if (environment() !== "browser") return;
  event.preventDefault();
  deferred = event as Prompt;
  window.dispatchEvent(new Event("install-ready"));
});
export function Install() {
  const [prompt, set] = useState(deferred);
  useEffect(() => {
    const update = () => set(deferred);
    window.addEventListener("install-ready", update);
    return () => window.removeEventListener("install-ready", update);
  }, []);
  if (environment() !== "browser") return null;
  if (prompt)
    return (
      <button
        className="button"
        onClick={() => {
          void prompt.prompt();
          deferred = null;
          set(null);
        }}
      >
        Установить приложение
      </button>
    );
  return /iPhone|iPad|iPod/.test(navigator.userAgent) ? (
    <details>
      <summary>Установить приложение</summary>Откройте в Safari → Поделиться →
      На экран «Домой». Может потребоваться повторный вход.
    </details>
  ) : null;
}
