import { expect, it } from "vitest";
import { validCode } from "../components/WebScanner";
it("accepts only opaque QR values", () => {
  const token = "a".repeat(43);
  for (const prefix of ["", "coffee-pass:v1:", "coffee-reward:v1:"])
    expect(validCode(prefix + token)).toBe(true);
  for (const value of ["", "https://example.org", token + " ", "12345"])
    expect(validCode(value)).toBe(false);
});
