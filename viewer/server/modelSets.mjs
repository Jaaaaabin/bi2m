// ======== Model sets (2026-11-19) ========
// The folders behind the sidebar's numbered buttons (page/modelSets.js): small
// named collections of models, e.g. one per paper, kept outside the library.
// BI2M_MODEL_SETS names a root folder; its sets.json lists the sets:
//
//   { "sets": [ { "id": "1", "title": "Grids", "dir": "p1" },
//               { "id": "3", "title": "Alterations", "dir": "p3",
//                 "groups": { "initial": "Initial", "single": "Single" } } ] }
//
// A set's .ifc files directly in its folder form one unnamed group; each
// subfolder's .ifc files form a group named after it (the labels and order in
// `groups` first, any other subfolder after them by name). Deeper folders and
// other files are ignored. Like the library route, a client only ever names a
// set id and a content key, never a path: this module maps the key back to a
// file of that set.
//
// Content keys (SHA-256, first 16 hex - server/api.mjs contentKeyOf) are cached
// in <root>/.bi2m-index.json by relative path, size and mtime, so a set of a few
// GB is hashed once, not on every listing.
import { createHash, randomUUID } from "node:crypto";
import { createReadStream, existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { rename, writeFile } from "node:fs/promises";
import path from "node:path";

const SET_ID_RE = /^[A-Za-z0-9_-]{1,16}$/;
const CACHE_NAME = ".bi2m-index.json";
const HASH_CONCURRENCY = 4;

// Inside `root` and not `root` itself.
function within(root, target) {
  const rel = path.relative(root, target);
  return rel !== "" && !rel.startsWith("..") && !path.isAbsolute(rel);
}

// The configured sets, or null when there is no root or no sets.json. An entry
// with a malformed id, a folder outside the root or a missing folder is dropped.
export function readModelSets(root) {
  if (!root) return null;
  const configFile = path.join(root, "sets.json");
  if (!existsSync(configFile)) return null;
  const raw = JSON.parse(readFileSync(configFile, "utf8"));
  const sets = [];
  for (const entry of Array.isArray(raw?.sets) ? raw.sets : []) {
    if (!entry || !SET_ID_RE.test(String(entry.id)) || typeof entry.dir !== "string") continue;
    if (path.isAbsolute(entry.dir)) continue;
    const dir = path.resolve(root, entry.dir);
    if (!within(root, dir) || !existsSync(dir) || !statSync(dir).isDirectory()) continue;
    sets.push({
      id: String(entry.id),
      title: typeof entry.title === "string" && entry.title ? entry.title : String(entry.id),
      dir: entry.dir,
      groups: entry.groups && typeof entry.groups === "object" ? entry.groups : {},
    });
  }
  return sets;
}

const byNumber = (a, b) => a.localeCompare(b, undefined, { numeric: true });

function ifcFilesIn(dir) {
  return readdirSync(dir, { withFileTypes: true })
    .filter((d) => d.isFile() && d.name.toLowerCase().endsWith(".ifc"))
    .map((d) => d.name)
    .sort(byNumber);
}

// [{id, label, names: [file name]}] for one set, in display order.
function groupLayout(root, set) {
  const base = path.resolve(root, set.dir);
  const subdirs = readdirSync(base, { withFileTypes: true })
    .filter((d) => d.isDirectory())
    .map((d) => d.name);
  const configured = Object.keys(set.groups).filter((g) => subdirs.includes(g));
  const rest = subdirs.filter((g) => !configured.includes(g)).sort(byNumber);
  const layout = [{ id: "", label: "", names: ifcFilesIn(base) }];
  for (const id of [...configured, ...rest]) {
    layout.push({ id, label: set.groups[id] || id, names: ifcFilesIn(path.join(base, id)) });
  }
  return layout.filter((g) => g.names.length);
}

function hashFile(file) {
  return new Promise((resolve, reject) => {
    const hash = createHash("sha256");
    createReadStream(file)
      .on("data", (chunk) => hash.update(chunk))
      .on("error", reject)
      .on("end", () => resolve(hash.digest("hex").slice(0, 16)));
  });
}

function readCache(root) {
  try {
    const raw = JSON.parse(readFileSync(path.join(root, CACHE_NAME), "utf8"));
    return raw && typeof raw.files === "object" && raw.files ? raw.files : {};
  } catch {
    return {};
  }
}

// Cache writes are queued per root and merge into what is on disk at write
// time, so two sets hashed at once neither collide on the temp file nor drop
// each other's keys. The temp name is unique in case two servers share a root.
const writeQueues = new Map();
function mergeIntoCache(root, files) {
  const write = async () => {
    const target = path.join(root, CACHE_NAME);
    const tmp = `${target}.${process.pid}.${randomUUID()}.tmp`;
    await writeFile(tmp, JSON.stringify({ schema: 1, files: { ...readCache(root), ...files } }));
    await rename(tmp, target);
  };
  const queued = (writeQueues.get(root) ?? Promise.resolve()).catch(() => {}).then(write);
  writeQueues.set(root, queued);
  return queued;
}

// Concurrent listings of one root share one pass, so two clicks never hash
// the same gigabytes twice.
const inFlight = new Map();

// Keys hashed by this process, by absolute path. The disk cache survives a
// restart; this copy covers a root where that cache cannot be written, so a
// read-only set is hashed once per process rather than on every request.
const memo = new Map();

// {rel path: {size, mtimeMs, key}} for the given files, hashing only what
// neither cache already holds for the same size and mtime.
async function keysFor(root, rels) {
  const cache = readCache(root);
  const result = {};
  const todo = [];
  for (const rel of rels) {
    const stat = statSync(path.join(root, rel));
    const hit = cache[rel] ?? memo.get(path.join(root, rel));
    if (
      hit &&
      hit.size === stat.size &&
      hit.mtimeMs === stat.mtimeMs &&
      typeof hit.key === "string"
    ) {
      result[rel] = hit;
    } else {
      todo.push([rel, stat]);
    }
  }
  if (!todo.length) return result;
  let next = 0;
  const worker = async () => {
    while (next < todo.length) {
      const [rel, stat] = todo[next++];
      result[rel] = {
        size: stat.size,
        mtimeMs: stat.mtimeMs,
        key: await hashFile(path.join(root, rel)),
      };
      memo.set(path.join(root, rel), result[rel]);
    }
  };
  await Promise.all(Array.from({ length: Math.min(HASH_CONCURRENCY, todo.length) }, worker));
  // Best-effort: a root the server cannot write to (a read-only mount, a
  // shared corpus folder) still lists; it just hashes again next time.
  await mergeIntoCache(root, result).catch((err) => {
    console.warn(`model sets: key cache not written in ${root}: ${err.code || err.message}`);
  });
  return result;
}

async function keyedLayout(root, set) {
  const layout = groupLayout(root, set);
  const relOf = (g, name) => path.join(set.dir, g.id, name);
  const rels = layout.flatMap((g) => g.names.map((name) => relOf(g, name)));
  const flightKey = `${root}\0${set.id}`;
  let pending = inFlight.get(flightKey);
  if (!pending) {
    pending = keysFor(root, rels).finally(() => inFlight.delete(flightKey));
    inFlight.set(flightKey, pending);
  }
  const keys = await pending;
  return layout.map((g) => ({
    id: g.id,
    label: g.label,
    files: g.names.map((name) => ({ rel: relOf(g, name), name, ...keys[relOf(g, name)] })),
  }));
}

// {id, title, groups: [{id, label, files: [{fileKey, fileName, sizeBytes}]}]}.
export async function listModelSet(root, set) {
  const layout = await keyedLayout(root, set);
  return {
    id: set.id,
    title: set.title,
    groups: layout.map((g) => ({
      id: g.id,
      label: g.label,
      files: g.files.map((f) => ({ fileKey: f.key, fileName: f.name, sizeBytes: f.size })),
    })),
  };
}

// X-File-Name value for a served model: percent-encoded, because Node refuses
// header values outside Latin-1 (a name like 办公楼.ifc would throw). Nothing
// reads the header to name the file - the client has the name from the list.
export function fileNameHeader(name) {
  return encodeURIComponent(name);
}

// The absolute path of the set's file with this content key, or null.
export async function resolveModelSetFile(root, set, fileKey) {
  const layout = await keyedLayout(root, set);
  for (const g of layout) {
    const hit = g.files.find((f) => f.key === fileKey);
    if (hit) return path.join(root, hit.rel);
  }
  return null;
}
