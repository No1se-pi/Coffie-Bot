import { useState, useEffect } from "react";
type Prompt = Event & { prompt: () => Promise<void> };
let deferred: Prompt | null = null;
window.addEventListener("beforeinstallprompt", (event) => {
  if (window.Telegram?.WebApp) return;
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
  if (
    window.Telegram?.WebApp ||
    window.matchMedia?.("(display-mode: standalone)").matches ||
    (navigator as Navigator & { standalone?: boolean }).standalone
  )
    return null;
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
