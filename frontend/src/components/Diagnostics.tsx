import { environment } from "../platform";
import { Component, useState, type ReactNode } from "react";
import { base, build, diagnosticState, renderFailure } from "../diagnostics";
import { Button } from "./ui";

export function CopyCode({ value }: { value: string }) {
  const [label, set] = useState("Скопировать");
  return (
    <Button
      type="button"
      variant="ghost"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          set("Скопировано");
        } catch {
          set("Выделите текст и скопируйте вручную");
        }
      }}
    >
      {label}
    </Button>
  );
}
export function Diagnostics() {
  const [server, set] = useState("не проверен");
  const summary = [
    "Версия " + build,
    "Среда — " +
      (environment() === "telegram"
        ? "Telegram"
        : environment() === "pwa"
          ? "PWA"
          : "браузер"),
    "Telegram SDK — " + (window.Telegram?.WebApp ? "загружен" : "не загружен"),
    "Service worker — " +
      (navigator.serviceWorker?.controller ? "активен" : "нет управления") +
      ", кеш приложения отключён",
    "API камеры — " +
      (typeof navigator.mediaDevices?.getUserMedia === "function"
        ? "доступен"
        : "недоступен"),
    "Сервер — " + server,
    "Сеть — " + (navigator.onLine ? "подключена" : "нет связи"),
    "Последняя синхронизация — " + (diagnosticState.lastSync || "нет данных"),
    diagnosticState.lastError || "Ошибок в этом сеансе нет",
    diagnosticState.lastCode
      ? "Код обращения: " + diagnosticState.lastCode
      : "",
  ].join("\n");
  async function check() {
    set("проверяем…");
    const controller = new AbortController();
    const stop = setTimeout(() => controller.abort(), 6000);
    try {
      const response = await fetch(base + "/health/ready", {
        signal: controller.signal,
        cache: "no-store",
      });
      set(
        response.ok && (await response.json()).status === "ok"
          ? "доступен · версия " +
              (response.headers.get("X-App-Version") ?? "неизвестна")
          : "недоступен",
      );
    } catch {
      set("нет ответа");
    } finally {
      clearTimeout(stop);
    }
  }
  return (
    <details
      className="panel"
      onToggle={(e) => {
        if (e.currentTarget.open) void check();
      }}
    >
      <summary>Помощь → Диагностика</summary>
      <p role="status" style={{ whiteSpace: "pre-line" }}>
        {summary}
      </p>
      <div className="action-row">
        <Button onClick={() => void check()}>Проверить ещё раз</Button>
        <CopyCode value={summary} />
      </div>
    </details>
  );
}
export class RenderBoundary extends Component<{ children: ReactNode }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    renderFailure();
    return { failed: true };
  }
  render() {
    return this.state.failed ? (
      <main role="alert">
        <p>
          Не удалось открыть экран. Обновите приложение и проверьте историю
          перед повтором операции.
        </p>
        <p>Код обращения: {diagnosticState.lastCode}</p>
        <button onClick={() => location.reload()}>Обновить</button>
      </main>
    ) : (
      this.props.children
    );
  }
}
