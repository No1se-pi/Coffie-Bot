// Launch data is an untrusted hint until the server verifies its signature.
export function launchData(hash = window.location.hash) {
  return new URLSearchParams(hash.replace(/^#/, "")).get("tgWebAppData") ?? "";
}
export function standalone() {
  return !!(
    window.matchMedia?.("(display-mode: standalone)").matches ||
    (navigator as Navigator & { standalone?: boolean }).standalone
  );
}
export function environment() {
  if (window.Telegram?.WebApp?.initData || launchData()) return "telegram";
  return standalone() ? "pwa" : "browser";
}
