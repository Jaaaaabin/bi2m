// ======== evidence.metrics in the intent panel (2026-11-19, G3) ========
// The panel showed only evidence.summary; a record's metrics (measured vs
// required, tolerances, counts) stayed invisible. Two pure helpers:
// measureLine() is the one-line "variable: actual (required ...)" an issue
// record carries; formatMetrics() is the key/value list shown when a row's
// evidence is expanded - compact, never a raw JSON dump.

const HIDDEN_KEYS = new Set(["memberCount", "generatedAt"]);
const DASH = "—";

function formatNumber(value) {
  return String(Number(value.toFixed(3)));
}

function formatValue(value) {
  if (value === null || value === undefined) return DASH;
  if (typeof value === "number") return formatNumber(value);
  if (Array.isArray(value)) return `${value.length} item${value.length === 1 ? "" : "s"}`;
  if (typeof value === "object") {
    const n = Object.keys(value).length;
    return `${n} entr${n === 1 ? "y" : "ies"}`;
  }
  return String(value);
}

/**
 * The metrics as [label, text] pairs, in the record's own key order.
 * @param {Record<string, any> | null | undefined} metrics
 * @returns {Array<[string, string]>}
 */
export function formatMetrics(metrics) {
  return Object.entries(metrics ?? {})
    .filter(([key]) => !HIDDEN_KEYS.has(key))
    .map(([key, value]) => [key, formatValue(value)]);
}

/**
 * "variable: actual unit (required r unit)" for a record that carries a
 * measurement (`actual`), else null.
 * @param {Record<string, any> | null | undefined} metrics
 * @returns {string | null}
 */
export function measureLine(metrics) {
  if (!metrics || metrics.actual === undefined) return null;
  const unit = metrics.unit ? ` ${metrics.unit}` : "";
  const required =
    metrics.required === null || metrics.required === undefined
      ? DASH
      : `${formatValue(metrics.required)}${unit}`;
  const name = metrics.variable ? `${metrics.variable}: ` : "";
  return `${name}${formatValue(metrics.actual)}${unit} (required ${required})`;
}
