// ======== Member colours by role and polarity (2026-11-19) ========
// Palette a2 of the papers round (notes/pp/VIS_PLAN.md §4b): one colour per
// display layer, the same for every category. Precedence for one member:
//   1. role "context"           -> gray (inert evidence, as before)
//   2. a role in ROLE_COLORS     -> that colour (issue red, dependency amber,
//                                   reference blue), whatever the polarity
//   3. a negative record         -> ISSUE_COLOR (G1: violations look like issues)
//   4. anything else             -> the category colour (unchanged look for
//                                   every existing positive record)
// Pure: highlighting.js turns the result into highlighter styles.

// Pure red: the nearest category colour (--intent-color-3, #d32f2f) is 80
// apart in RGB; the first choice, #d32f2f itself, made every positive record
// of a slot-3 category (structural among them) look like an issue.
// style.css --issue-color must match (the panel badge).
export const ISSUE_COLOR = "#ff0000";

export const ROLE_COLORS = Object.freeze({
  issue: ISSUE_COLOR,
  bounding: "#f59e0b",
  hosted: "#fcd34d",
  adjacent: "#fde68a",
  principal: "#1d4ed8",
  supplementary: "#60a5fa",
});

/**
 * Member GUIDs of one intent record grouped by the colour they are painted.
 * @param {{polarity?: string, members?: Array<{guid: string, role?: string}>}} intent
 * @param {string} categoryColor - the record's category colour
 * @param {string} grayColor - the colour for "context" members
 * @returns {Record<string, string[]>} hex colour -> GUIDs, in member order
 */
export function memberColorGroups(intent, categoryColor, grayColor) {
  const negative = intent?.polarity === "negative";
  const groups = {};
  for (const member of intent?.members ?? []) {
    let color;
    if (member.role === "context") color = grayColor;
    else if (Object.hasOwn(ROLE_COLORS, member.role)) color = ROLE_COLORS[member.role];
    else if (negative) color = ISSUE_COLOR;
    else color = categoryColor;
    (groups[color] ||= []).push(member.guid);
  }
  return groups;
}
