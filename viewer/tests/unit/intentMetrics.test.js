// viewer/panels/intentMetrics.js: evidence.metrics as the intent panel shows them.
import { describe, expect, it } from "vitest";
import { formatMetrics, measureLine } from "../../panels/intentMetrics.js";

describe("formatMetrics", () => {
  it("summarises arrays and objects, shows null as a dash", () => {
    expect(
      formatMetrics({
        toleranceM: 0.01,
        storeyRows: [1, 2, 3],
        values: { a: 1, b: 2 },
        required: null,
      }),
    ).toEqual([
      ["toleranceM", "0.01"],
      ["storeyRows", "3 items"],
      ["values", "2 entries"],
      ["required", "—"],
    ]);
  });

  it("shows numbers with at most 3 decimals and no trailing zeros", () => {
    expect(formatMetrics({ a: 0.9184, b: 250, c: 2.5 })).toEqual([
      ["a", "0.918"],
      ["b", "250"],
      ["c", "2.5"],
    ]);
  });

  it("leaves out memberCount and generatedAt", () => {
    expect(formatMetrics({ memberCount: 40, generatedAt: "x", clause: "IBC 1020.2" })).toEqual([
      ["clause", "IBC 1020.2"],
    ]);
  });
});

describe("measureLine", () => {
  it("states measured against required, with the unit", () => {
    expect(
      measureLine({ actual: 0.918, required: null, unit: "m", variable: "corridor width" }),
    ).toBe("corridor width: 0.918 m (required —)");
    expect(
      measureLine({ actual: 275.44, required: 250, unit: "ft", variable: "travel distance" }),
    ).toBe("travel distance: 275.44 ft (required 250 ft)");
  });

  it("is null when the record carries no measurement", () => {
    expect(measureLine({})).toBeNull();
  });
});
