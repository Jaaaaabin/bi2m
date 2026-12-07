// page/modelSets.js: the list markup of a numbered model-set popover.
import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchModelSet, modelSetListMarkup } from "../../page/modelSets.js";

const file = (fileName, fileKey = "0123456789abcdef", sizeBytes = 2048) => ({
  fileName,
  fileKey,
  sizeBytes,
});

function parse(markup) {
  const items = [
    ...markup.matchAll(/<button[^>]*data-file-key="([^"]*)"[^>]*data-file-name="([^"]*)"/g),
  ].map((m) => [m[1], m[2]]);
  const heads = [
    ...markup.matchAll(/<div class="library-models-subhead"[^>]*>([^<]*)<\/div>/g),
  ].map((m) => m[1]);
  return { items, heads };
}

describe("modelSetListMarkup", () => {
  it("shows a lone group flat, without a heading", () => {
    const { items, heads } = parse(
      modelSetListMarkup([
        { id: "", label: "", files: [file("case1_AR.ifc"), file("case2_AP.ifc")] },
      ]),
    );
    expect(items.map((i) => i[1])).toEqual(["case1_AR.ifc", "case2_AP.ifc"]);
    expect(heads).toEqual([]);
  });

  it("heads each of several groups with its label and count, in order", () => {
    const { items, heads } = parse(
      modelSetListMarkup([
        { id: "initial", label: "Initial", files: [file("a0.ifc")] },
        { id: "single", label: "Single", files: [file("s1.ifc"), file("s2.ifc")] },
      ]),
    );
    expect(heads).toEqual(["Initial · 1", "Single · 2"]);
    expect(items.map((i) => i[1])).toEqual(["a0.ifc", "s1.ifc", "s2.ifc"]);
  });

  it("escapes file names", () => {
    const markup = modelSetListMarkup([{ id: "", label: "", files: [file('a"<b>.ifc')] }]);
    expect(markup).not.toContain("<b>");
    expect(markup).toContain("a&quot;&lt;b&gt;.ifc");
  });
});

describe("fetchModelSet", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("asks again after a failed listing instead of keeping the failure", async () => {
    const replies = [
      { status: 500, body: { ok: false, error: "sets.json unreadable" } },
      { status: 200, body: { ok: true, id: "9", title: "T", groups: [] } },
    ];
    const fetchStub = vi.fn(async () => {
      const r = replies.shift();
      return new Response(JSON.stringify(r.body), {
        status: r.status,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchStub);
    expect((await fetchModelSet("9")).ok).toBe(false);
    expect((await fetchModelSet("9")).ok).toBe(true);
    expect(fetchStub).toHaveBeenCalledTimes(2);
  });
});
