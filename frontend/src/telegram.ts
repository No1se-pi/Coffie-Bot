import { launchData } from "./platform";
import { observe } from "./diagnostics";
declare global {
  interface Window {
    Telegram?: {
      WebApp?: {
        initData?: string;
        colorScheme?: "light" | "dark";
        ready?: () => void;
        expand?: () => void;
        requestContact?: (callback?: (shared: boolean) => void) => void;
        closeScanQrPopup?: () => void;
        showScanQrPopup?: (
          params: { text?: string },
          callback: (value: string) => boolean | void,
        ) => void;
        onEvent?: (name: string, callback: () => void) => void;
        offEvent?: (name: string, callback: () => void) => void;
      };
    };
  }
}

export function initializeTelegram(): () => void {
  const webApp = window.Telegram?.WebApp;
  const applyTheme = () => {
    document.documentElement.dataset.telegramTheme =
      webApp?.colorScheme ?? "light";
  };

  webApp?.ready?.();
  webApp?.expand?.();
  applyTheme();
  webApp?.onEvent?.("themeChanged", applyTheme);

  return () => webApp?.offEvent?.("themeChanged", applyTheme);
}

export function getTelegramInitData(): string {
  return window.Telegram?.WebApp?.initData || launchData();
}

export function scanQrWithTelegram(onResult: (value: string) => void): boolean {
  const webApp = window.Telegram?.WebApp;
  if (!webApp?.showScanQrPopup) return false;

  // In a browser the SDK can expose methods that throw WebAppMethodUnsupported.
  try {
    webApp.showScanQrPopup(
      { text: "Наведите камеру на QR-код карты" },
      (value) => {
        if (!value) return false;
        onResult(value);
        closeTelegramScanner();
        return true;
      },
    );
  } catch {
    observe("app", "camera");
    return false;
  }
  return true;
}

export function closeTelegramScanner(): void {
  try {
    window.Telegram?.WebApp?.closeScanQrPopup?.();
  } catch {
    /* No native scanner in this client. */
  }
}

export type TelegramContactRequestResult = "sent" | "cancelled" | "unsupported";

export function requestTelegramContact(): Promise<TelegramContactRequestResult> {
  const webApp = window.Telegram?.WebApp;
  if (!webApp?.requestContact) return Promise.resolve("unsupported");

  // Telegram sends the verified Contact to the bot; the Mini App receives only
  // the consent result and never has to trust a phone typed into the browser.
  return new Promise((resolve) => {
    const timeout = setTimeout(() => {
      observe("phone", "timeout");
      resolve("unsupported");
    }, 60000);
    try {
      webApp.requestContact?.((shared) => {
        clearTimeout(timeout);
        observe("phone", shared ? "contact" : "cancelled");
        resolve(shared ? "sent" : "cancelled");
      });
    } catch {
      clearTimeout(timeout);
      observe("phone", "failed");
      resolve("unsupported");
    }
  });
}

export {};
