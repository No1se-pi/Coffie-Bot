// Never enqueue URLs, form values, error strings or credentials.
import { environment } from "./platform";
export const build = "20261222.2";
type Flow =
  | "app"
  | "promotion"
  | "balance"
  | "phone"
  | "receipt"
  | "review"
  | "order"
  | "auth"
  | "other";
type Stage =
  | "parsed"
  | "valid"
  | "retry"
  | "open"
  | "ready"
  | "click"
  | "invalid"
  | "selected"
  | "uploaded"
  | "saved"
  | "rendered"
  | "network"
  | "offline"
  | "resume"
  | "exception"
  | "chunk"
  | "camera"
  | "timeout"
  | "rejected"
  | "react"
  | "failed"
  | "received"
  | "send"
  | "contact"
  | "cancelled"
  | "stale";
export function code() {
  if (!globalThis.crypto?.getRandomValues) return "";
  return (
    "CF-" +
    Array.from(crypto.getRandomValues(new Uint8Array(6)), (n) =>
      n.toString(16).padStart(2, "0"),
    )
      .join("")
      .toUpperCase()
  );
}
export const base = (import.meta.env.VITE_API_BASE_URL ?? "/api/v1").replace(
  /\/$/,
  "",
);
export const diagnosticState = { lastSync: "", lastCode: "", lastError: "" };
let sendToken: (() => string | null) | undefined;
let queue: {
  created: number;
  event: Record<string, string | boolean | number>;
}[] = [];
let busy = false;
let attempts = 0;
let timer: number | undefined;
// Correlate a rendered resource without decorating, retaining or logging its contents.
const responses = new WeakMap<object, string>();
export function parsed(value: unknown, id: string) {
  if (value && typeof value === "object") responses.set(value, id);
}
// Associate only an actual result render with the originating financial command.
let rendering = "";
export function relayResult<T extends object>(raw: object, value: T): T {
  const id = responses.get(raw);
  if (id) responses.set(value, id);
  return value;
}
export function renderingResult(value: object) {
  rendering = responses.get(value) ?? "";
  const active = rendering;
  setTimeout(() => {
    if (rendering === active) rendering = "";
  }, 1000);
}
export function renderFailure() {
  observe("app", "react", rendering || code());
  rendering = "";
}
export function displayed(flow: Flow, value: object) {
  const id = responses.get(value);
  if (id) {
    observe(flow, "rendered", id);
    responses.delete(value);
    if (rendering === id) rendering = "";
  }
}
export function observe(flow: Flow, stage: Stage, id = code(), status = 0) {
  if (!id) return;
  if (
    [
      "network",
      "timeout",
      "exception",
      "chunk",
      "react",
      "failed",
      "rejected",
      "offline",
      "camera",
      "stale",
    ].includes(stage)
  ) {
    diagnosticState.lastCode = id;
    diagnosticState.lastError =
      stage === "network" || stage === "offline"
        ? "Нет связи с сервером"
        : status === 403
          ? "Недостаточно прав"
          : stage === "camera"
            ? "Сканер недоступен"
            : "Не удалось выполнить действие";
  }
  if (!sendToken) return;
  const tg = window.Telegram?.WebApp as
    { platform?: string; version?: string } | undefined;
  const medium = environment();
  const platform = medium === "telegram" ? (tg?.platform ?? "unknown") : medium;
  const api = tg?.version ?? "";
  const elapsed = Math.min(86400000, Math.floor(performance.now()));
  queue.push({
    created: Date.now(),
    event: {
      code: id,
      stage,
      flow,
      status,
      build,
      elapsed,
      width: Math.min(innerWidth, 10000),
      visible: document.visibilityState === "visible",
      online: navigator.onLine,
      platform: /^(ios|android|web|tdesktop|macos|weba|webk|pwa|browser)$/.test(
        platform,
      )
        ? platform
        : "unknown",
      api: /^\d{1,2}\.\d{1,2}$/.test(api) ? api : "unknown",
    },
  });
  queue = queue.slice(-60);
  schedule();
}
function schedule() {
  if (timer === undefined && !busy && attempts < 4)
    timer = window.setTimeout(
      () => {
        timer = undefined;
        void flush();
      },
      1200 * 2 ** attempts,
    );
}
async function flush() {
  const token = sendToken?.();
  queue = queue.filter((row) => Date.now() - row.created < 300000);
  if (!token || !queue.length || busy || !navigator.onLine) return;
  busy = true;
  const batch = queue.splice(0, 20);
  const controller = new AbortController();
  const stop = setTimeout(() => controller.abort(), 6000);
  try {
    const r = await fetch(base + "/diagnostics", {
      method: "POST",
      headers: {
        ...(token === "cookie"
          ? { "X-Coffie-Web": "1" }
          : { Authorization: "Bearer " + token }),
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ events: batch.map((r) => r.event) }),
      signal: controller.signal,
    });
    if (r.status >= 500 || r.status === 429) throw new Error("temporary");
    attempts = 0;
  } catch {
    attempts++;
    queue = [...batch, ...queue].slice(-60);
  } finally {
    clearTimeout(stop);
    busy = false;
    if (queue.length) schedule();
  }
}
export function installDiagnostics(token: () => string | null) {
  sendToken = token;
  window.addEventListener(
    "error",
    (event) =>
      observe(
        "app",
        event.target instanceof HTMLScriptElement ? "chunk" : "exception",
      ),
    true,
  );
  window.addEventListener("vite:preloadError", () => observe("app", "stale"));
  window.addEventListener("unhandledrejection", () =>
    observe("app", "rejected"),
  );
  window.addEventListener("offline", () => observe("app", "offline"));
  const resume = () => {
    attempts = 0;
    observe("app", "resume");
  };
  window.addEventListener("online", resume);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") resume();
  });
}
export function requestFlow(path: string): Flow {
  if (path.includes("/staff/operations/")) return "balance";
  if (path.includes("promotions")) return "promotion";
  if (path.includes("receipts")) return "receipt";
  if (path.includes("accruals")) return "review";
  if (path.includes("orders")) return "order";
  if (path.includes("/auth/")) return "auth";
  if (path.includes("identities")) return "phone";
  if (path.includes("/me/")) return "balance";
  return "other";
}
