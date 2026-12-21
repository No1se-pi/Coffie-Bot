import { expect, it } from "vitest";
import nginx from "../../nginx.conf?raw";

it("permits private receipt previews only in the image policy", () => {
  const policy = nginx.match(/Content-Security-Policy "([^"]+)"/)?.[1];
  expect(policy).toBeDefined();
  const blobs = policy?.split(";").filter((line) => line.includes("blob:"));
  expect(blobs).toHaveLength(1);
  expect(blobs?.[0]?.trim()).toMatch(/^img-src .*\bblob:/);
});
