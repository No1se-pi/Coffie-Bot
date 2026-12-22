import { expect, it } from "vitest";
import { validCode } from "../components/WebScanner";
it("accepts only opaque QR values", () => {
  const token = "a".repeat(43);
  for (const prefix of ["", "coffee-pass:v1:", "coffee-reward:v1:"])
    expect(validCode(prefix + token)).toBe(true);
  for (const value of ["", "https://example.org", token + " ", "12345"])
    expect(validCode(value)).toBe(false);
});

import { environment, launchData } from "../platform";
import { getTelegramInitData } from "../telegram";
it("preserves encoded launch fields when SDK is unavailable", () => {
  const raw = "user=%7B%22id%22%3A1%7D&hash=a+b";
  const original = location.hash;
  try {
    location.hash = "tgWebAppVersion=8&tgWebAppData=" + encodeURIComponent(raw);
    expect(getTelegramInitData()).toBe(raw);
    expect(environment()).toBe("telegram");
    expect(launchData("#tgWebAppVersion=8")).toBe("");
  } finally {
    location.hash = original;
  }
});
