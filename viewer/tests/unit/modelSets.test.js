// server/modelSets.mjs: the folders behind the sidebar's numbered model-set
// buttons. Real files in a temp directory, no mocks.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createHash } from "node:crypto";
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import {
  fileNameHeader,
  listModelSet,
  readModelSets,
  resolveModelSetFile,
} from "../../server/modelSets.mjs";

const keyOf = (text) => createHash("sha256").update(text).digest("hex").slice(0, 16);

let root;
function put(rel, text) {
  const file = path.join(root, rel);
  mkdirSync(path.dirname(file), { recursive: true });
  writeFileSync(file, text);
}
function config(sets) {
  put("sets.json", JSON.stringify({ sets }));
}

beforeEach(() => {
  root = mkdtempSync(path.join(tmpdir(), "bi2m-model-sets-"));
});
afterEach(() => {
  rmSync(root, { recursive: true, force: true });
});

describe("readModelSets", () => {
  it("is null when no root is configured or the root has no sets.json", () => {
    expect(readModelSets(null)).toBeNull();
    expect(readModelSets(root)).toBeNull();
  });

  it("returns the configured sets in file order", () => {
    put("p1/a.ifc", "a");
    put("p2/b.ifc", "b");
    config([
      { id: "2", title: "Healing", dir: "p2" },
      { id: "1", title: "Grids", dir: "p1" },
    ]);
    expect(readModelSets(root).map((s) => [s.id, s.title, s.dir])).toEqual([
      ["2", "Healing", "p2"],
      ["1", "Grids", "p1"],
    ]);
  });

  it("drops a set whose id is not a short token or whose folder is outside the root or missing", () => {
    put("ok/a.ifc", "a");
    mkdirSync(path.join(path.dirname(root), path.basename(root) + "-outside"), { recursive: true });
    config([
      { id: "1", title: "Fine", dir: "ok" },
      { id: "../x", title: "Bad id", dir: "ok" },
      { id: "2", title: "Escapes", dir: `../${path.basename(root)}-outside` },
      { id: "3", title: "Absolute", dir: "/etc" },
      { id: "4", title: "Missing", dir: "nope" },
    ]);
    expect(readModelSets(root).map((s) => s.id)).toEqual(["1"]);
    rmSync(path.join(path.dirname(root), path.basename(root) + "-outside"), { recursive: true });
  });
});

describe("listModelSet", () => {
  it("lists a flat folder as one unnamed group, content-keyed and sorted by number", async () => {
    put("p1/case10.ifc", "ten");
    put("p1/case2.ifc", "two");
    put("p1/notes.txt", "not a model");
    config([{ id: "1", title: "Grids", dir: "p1" }]);
    const [set] = readModelSets(root);
    const listed = await listModelSet(root, set);
    expect(listed.groups).toEqual([
      {
        id: "",
        label: "",
        files: [
          { fileKey: keyOf("two"), fileName: "case2.ifc", sizeBytes: 3 },
          { fileKey: keyOf("ten"), fileName: "case10.ifc", sizeBytes: 3 },
        ],
      },
    ]);
  });

  it("turns subfolders into groups, configured ones first with their labels, the rest by name", async () => {
    put("p3/single/s1.ifc", "s1");
    put("p3/initial/a0.ifc", "a0");
    put("p3/combo/c1.ifc", "c1");
    put("p3/extra/e1.ifc", "e1");
    put("p3/empty/readme.txt", "nothing");
    config([
      {
        id: "3",
        title: "Alterations",
        dir: "p3",
        groups: { initial: "Initial", single: "Single", combo: "Combo" },
      },
    ]);
    const [set] = readModelSets(root);
    const listed = await listModelSet(root, set);
    expect(listed.groups.map((g) => [g.id, g.label, g.files.map((f) => f.fileName)])).toEqual([
      ["initial", "Initial", ["a0.ifc"]],
      ["single", "Single", ["s1.ifc"]],
      ["combo", "Combo", ["c1.ifc"]],
      ["extra", "extra", ["e1.ifc"]],
    ]);
  });

  it("reuses the cached key of an unchanged file and re-hashes a changed one", async () => {
    put("p1/a.ifc", "first");
    put("p1/b.ifc", "bee");
    config([{ id: "1", title: "Grids", dir: "p1" }]);
    const [set] = readModelSets(root);
    await listModelSet(root, set);

    // Poison the cached key of a.ifc: if the cache is honoured, the poisoned
    // key comes back; once the file changes, the real key must replace it.
    const cacheFile = path.join(root, ".bi2m-index.json");
    const cache = JSON.parse(readFileSync(cacheFile, "utf8"));
    const entry = Object.keys(cache.files).find((k) => k.endsWith("a.ifc"));
    cache.files[entry].key = "0123456789abcdef";
    writeFileSync(cacheFile, JSON.stringify(cache));
    const again = await listModelSet(root, set);
    expect(again.groups[0].files.find((f) => f.fileName === "a.ifc").fileKey).toBe(
      "0123456789abcdef",
    );

    put("p1/a.ifc", "second, longer");
    const changed = await listModelSet(root, set);
    expect(changed.groups[0].files.find((f) => f.fileName === "a.ifc").fileKey).toBe(
      keyOf("second, longer"),
    );
  });
});

describe("listModelSet, concurrently", () => {
  it("lists two sets that both need hashing at the same time without failing", async () => {
    for (let i = 0; i < 20; i++) {
      put(`p1/a${i}.ifc`, `a${i}`);
      put(`p2/b${i}.ifc`, `b${i}`);
    }
    config([
      { id: "1", title: "Grids", dir: "p1" },
      { id: "2", title: "Healing", dir: "p2" },
    ]);
    const [one, two] = readModelSets(root);
    const [l1, l2] = await Promise.all([listModelSet(root, one), listModelSet(root, two)]);
    expect(l1.groups[0].files).toHaveLength(20);
    expect(l2.groups[0].files).toHaveLength(20);
    // Both sets end up in the one cache.
    const cache = JSON.parse(readFileSync(path.join(root, ".bi2m-index.json"), "utf8"));
    expect(Object.keys(cache.files)).toHaveLength(40);
  });
});

describe("resolveModelSetFile", () => {
  it("finds a file of the set by content key and nothing outside the set", async () => {
    put("p1/a.ifc", "alpha");
    put("p2/b.ifc", "beta");
    config([
      { id: "1", title: "Grids", dir: "p1" },
      { id: "2", title: "Healing", dir: "p2" },
    ]);
    const [one] = readModelSets(root);
    expect(await resolveModelSetFile(root, one, keyOf("alpha"))).toBe(
      path.join(root, "p1", "a.ifc"),
    );
    expect(await resolveModelSetFile(root, one, keyOf("beta"))).toBeNull();
    expect(await resolveModelSetFile(root, one, "0000000000000000")).toBeNull();
  });
});

describe("listModelSet on a root the server cannot write to", () => {
  it("still lists the set; the key cache is best-effort", async () => {
    put("p1/a.ifc", "alpha");
    config([{ id: "1", title: "Grids", dir: "p1" }]);
    const [set] = readModelSets(root);
    chmodSync(root, 0o555);
    try {
      const listed = await listModelSet(root, set);
      expect(listed.groups[0].files.map((f) => f.fileKey)).toEqual([keyOf("alpha")]);
    } finally {
      chmodSync(root, 0o755);
    }
  });

  it("does not hash the set again on the next call when the cache could not be written", async () => {
    put("p1/a.ifc", "alpha");
    config([{ id: "1", title: "Grids", dir: "p1" }]);
    const [set] = readModelSets(root);
    chmodSync(root, 0o555);
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    try {
      await listModelSet(root, set);
      await listModelSet(root, set);
      expect(await resolveModelSetFile(root, set, keyOf("alpha"))).toBe(
        path.join(root, "p1", "a.ifc"),
      );
      // Only the first call had anything to hash, so only it tried to write the cache.
      expect(warn).toHaveBeenCalledTimes(1);
    } finally {
      warn.mockRestore();
      chmodSync(root, 0o755);
    }
  });
});

describe("fileNameHeader", () => {
  it("makes any file name a valid header value that decodes back", () => {
    for (const name of ["case1_AR.ifc", "a b.ifc", "Büro.ifc", "办公楼.ifc"]) {
      const value = fileNameHeader(name);
      expect(value).toMatch(/^[\x21-\x7e]+$/);
      expect(decodeURIComponent(value)).toBe(name);
    }
  });
});
