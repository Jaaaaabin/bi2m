// viewer/intentColors.js: which colour each member of an intent record gets
// (palette a2, notes/pp/VIS_PLAN.md §4b).
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ISSUE_COLOR, ROLE_COLORS, memberColorGroups } from "../../intentColors.js";

const CATEGORY = "#123456";
const GRAY = "#9e9e9e";
const record = (polarity, members) => ({
  ...(polarity ? { polarity } : {}),
  members: members.map(([guid, role]) => ({ guid, role })),
});

describe("memberColorGroups", () => {
  it("keeps the category colour for positive records with member/base/intermediate/top", () => {
    const groups = memberColorGroups(
      record("positive", [
        ["a", "member"],
        ["b", "base"],
        ["c", "intermediate"],
        ["d", "top"],
      ]),
      CATEGORY,
      GRAY,
    );
    expect(groups).toEqual({ [CATEGORY]: ["a", "b", "c", "d"] });
  });

  it("keeps context gray", () => {
    for (const polarity of ["positive", "negative"]) {
      const groups = memberColorGroups(
        record(polarity, [
          ["a", "member"],
          ["z", "context"],
        ]),
        CATEGORY,
        GRAY,
      );
      expect(groups[GRAY]).toEqual(["z"]);
    }
  });

  it("paints non-context members of a negative record in the issue colour", () => {
    const groups = memberColorGroups(
      record("negative", [
        ["a", "member"],
        ["b", "top"],
      ]),
      CATEGORY,
      GRAY,
    );
    expect(groups).toEqual({ [ISSUE_COLOR]: ["a", "b"] });
  });

  it("uses the a2 role colours whatever the polarity", () => {
    const roles = {
      issue: ISSUE_COLOR,
      bounding: "#f59e0b",
      hosted: "#fcd34d",
      adjacent: "#fde68a",
      principal: "#1d4ed8",
      supplementary: "#60a5fa",
    };
    expect(ROLE_COLORS).toEqual(roles);
    for (const polarity of ["positive", "negative"]) {
      for (const [role, color] of Object.entries(roles)) {
        expect(memberColorGroups(record(polarity, [["g", role]]), CATEGORY, GRAY)).toEqual({
          [color]: ["g"],
        });
      }
    }
  });

  it("treats a missing polarity as positive", () => {
    expect(memberColorGroups(record(null, [["a", "member"]]), CATEGORY, GRAY)).toEqual({
      [CATEGORY]: ["a"],
    });
  });
});

// Fix-pass F1 (2026-11-19): the issue red was --intent-color-3, so every
// positive record of a category in slot 3 (structural among them) looked
// like an issue. The a2 colours must stay apart from the category palette in
// both themes, and the panel badge must use the same issue colour.
describe("a2 colours against the category palette (style.css)", () => {
  const css = readFileSync(new URL("../../style.css", import.meta.url), "utf8");
  const palette = [...css.matchAll(/--intent-color-\d+:\s*(#[0-9a-fA-F]{6})/g)].map((m) =>
    m[1].toLowerCase(),
  );
  const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const dist = (a, b) => Math.hypot(...rgb(a).map((v, i) => v - rgb(b)[i]));

  it("reads both themes' palettes", () => {
    expect(palette.length).toBeGreaterThanOrEqual(18);
  });

  it("keeps the issue colour clear of every category colour", () => {
    expect(palette).not.toContain(ISSUE_COLOR.toLowerCase());
    expect(Math.min(...palette.map((c) => dist(c, ISSUE_COLOR)))).toBeGreaterThanOrEqual(75);
  });

  it("uses no category colour as a role colour", () => {
    for (const color of Object.values(ROLE_COLORS))
      expect(palette).not.toContain(color.toLowerCase());
  });

  it("paints the panel badge in the same issue colour", () => {
    expect(css).toMatch(new RegExp(`--issue-color:\\s*${ISSUE_COLOR}`, "i"));
    expect(css).toMatch(/\.intent-issue-badge\s*\{[^}]*background:\s*var\(--issue-color\)/);
  });
});
