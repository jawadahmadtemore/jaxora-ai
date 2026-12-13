import { describe, expect, it } from "vitest";
import { translate } from "../translate";

const dicts = {
  en: { hello: "Hello", only_en: "Only English" },
  ps: { hello: "سلام" },
};

describe("translate", () => {
  it("returns the language string when present", () => {
    expect(translate(dicts, "ps", "hello")).toBe("سلام");
  });
  it("falls back to English for missing keys", () => {
    expect(translate(dicts, "ps", "only_en")).toBe("Only English");
  });
  it("falls back to the key itself when unknown everywhere", () => {
    expect(translate(dicts, "de", "nope")).toBe("nope");
  });
});
