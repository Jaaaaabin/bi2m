// ======== Model sets (the numbered sidebar buttons, 2026-11-19) ========
// One button per set configured on the server (BI2M_MODEL_SETS, see
// server/modelSets.mjs), labelled with the set's id ("1", "2", "3") and its
// title as the tooltip. Each opens one shared popover listing that set's
// models, grouped by subfolder, with a filter box; picking one fetches it by
// content key and hands the File to the loader's normal intake, exactly like
// the Library button (page/libraryModels.js), whose popover styles it reuses.
// Without a configured server the buttons never appear. Read-only: nothing
// here uploads, tiles or runs recognition.
import { fetchModelFile, formatFileSize, formatProgress } from "./fetchFile.js";
import { dismissOnOutsideInteraction } from "./popover.js";

const escapeHtml = (text) =>
  String(text).replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );

function itemMarkup(f) {
  const name = escapeHtml(f.fileName);
  return `
    <button type="button" class="library-models-item" data-file-key="${escapeHtml(f.fileKey)}" data-file-name="${name}" title="content key ${escapeHtml(f.fileKey)}">
      <span class="library-models-item-name">${name}</span>
      <span class="library-models-item-key">${escapeHtml(f.fileKey)}</span>
      <span class="library-models-item-size">${formatFileSize(f.sizeBytes)}</span>
    </button>`;
}

// Groups in order; a lone group is shown flat, several get a "label · count"
// heading each (never a fold - short-control-names rule).
export function modelSetListMarkup(groups) {
  const shown = groups.filter((g) => g.files.length);
  if (shown.length === 1) return shown[0].files.map(itemMarkup).join("");
  return shown
    .map(
      (g) =>
        `<div class="library-models-subhead">${escapeHtml(g.label || g.id)} · ${g.files.length}</div>` +
        g.files.map(itemMarkup).join(""),
    )
    .join("");
}

async function getJson(url) {
  const res = await fetch(url);
  if (!(res.headers.get("Content-Type") || "").includes("json")) return null; // static host
  return res.json();
}

// One list request per set and page. Only a successful listing is kept: an
// error reply or a failed request is asked again on the next click.
const listPromises = new Map();
export function fetchModelSet(id) {
  if (!listPromises.has(id)) {
    const forget = () => listPromises.delete(id);
    listPromises.set(
      id,
      getJson(`/api/model-sets?set=${encodeURIComponent(id)}`).then(
        (payload) => {
          if (!payload?.ok) forget();
          return payload;
        },
        (err) => {
          forget();
          throw err;
        },
      ),
    );
  }
  return listPromises.get(id);
}

function fetchSetModelFile(setId, fileKey, fileName, onProgress) {
  const url = `/api/model-sets?set=${encodeURIComponent(setId)}&fileKey=${encodeURIComponent(fileKey)}`;
  return fetchModelFile(url, fileName, {
    onProgress,
    validate: (res) => {
      const served = res.headers.get("X-Content-Key");
      if (served && served !== fileKey)
        throw new Error(`Server served ${served}, expected ${fileKey}.`);
    },
    errorMessage: async (res) => {
      try {
        const body = await res.json();
        if (body?.error) return body.error;
      } catch {
        // not JSON - keep the status text
      }
      return `Server responded ${res.status}`;
    },
  });
}

function wireList(flyout, setId, { onFile, close }) {
  const search = flyout.querySelector(".library-models-search");
  const items = [...flyout.querySelectorAll(".library-models-item")];
  const heads = [...flyout.querySelectorAll(".library-models-subhead")];
  search.addEventListener("input", () => {
    const query = search.value.trim().toLowerCase();
    for (const item of items) {
      const { fileName, fileKey } = item.dataset;
      item.hidden =
        Boolean(query) && !(fileName.toLowerCase().includes(query) || fileKey.startsWith(query));
    }
    for (const head of heads) {
      let node = head.nextElementSibling;
      let any = false;
      while (node && !node.classList.contains("library-models-subhead")) {
        if (!node.hidden) any = true;
        node = node.nextElementSibling;
      }
      head.hidden = Boolean(query) && !any;
    }
  });
  search.focus();

  for (const itemBtn of items) {
    const nameEl = itemBtn.querySelector(".library-models-item-name");
    const originalName = nameEl.textContent;
    itemBtn.addEventListener("click", async () => {
      const { fileKey, fileName } = itemBtn.dataset;
      itemBtn.disabled = true;
      nameEl.textContent = "Loading…";
      try {
        const file = await fetchSetModelFile(setId, fileKey, fileName, (received, total) => {
          nameEl.textContent = formatProgress(received, total);
        });
        close();
        await onFile(file);
      } catch (err) {
        console.error("Could not load model-set model:", err);
        nameEl.textContent = originalName;
        itemBtn.disabled = false;
        const status = document.createElement("div");
        status.className = "library-models-status";
        status.textContent = err.message;
        flyout.prepend(status);
      }
    });
  }
}

// `onFile(file)` receives the fetched File; the loader routes it like any other.
export async function initModelSetButtons({ onFile }) {
  const group = document.getElementById("model-sets-group");
  const flyout = document.getElementById("model-sets-flyout");
  if (!group || !flyout) return;

  let payload;
  try {
    payload = await getJson("/api/model-sets");
  } catch {
    return; // no server: no buttons
  }
  if (!payload?.ok || !payload.sets?.length) return;

  let openSet = null;
  const close = () => {
    flyout.hidden = true;
    openSet = null;
  };
  // The whole button group is the trigger: a pointerdown on any set button is
  // handled by that button's own click (toggle or switch set), not as "outside".
  dismissOnOutsideInteraction({ flyout, trigger: group, close });

  for (const set of payload.sets) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "model-set-btn";
    btn.id = `model-set-btn-${set.id}`;
    btn.dataset.set = set.id;
    btn.title = set.title;
    btn.setAttribute("aria-label", set.title);
    btn.textContent = set.id;
    group.append(btn);

    btn.addEventListener("click", async () => {
      if (!flyout.hidden && openSet === set.id) {
        close();
        return;
      }
      openSet = set.id;
      const rect = btn.getBoundingClientRect();
      const rowRect = group.getBoundingClientRect();
      flyout.style.top = `${rect.top}px`;
      flyout.style.left = `${rowRect.right + 8}px`;
      flyout.hidden = false;
      flyout.innerHTML = `<div class="library-models-status">Loading… (the first listing hashes the set once)</div>`;

      let listed;
      try {
        listed = await fetchModelSet(set.id);
      } catch (err) {
        if (openSet === set.id)
          flyout.innerHTML = `<div class="library-models-status">Could not reach the server: ${escapeHtml(err.message)}</div>`;
        return;
      }
      if (openSet !== set.id) return; // another set was opened meanwhile
      const files = listed?.groups?.flatMap((g) => g.files) ?? [];
      if (!listed?.ok || !files.length) {
        flyout.innerHTML = `<div class="library-models-status">${escapeHtml(listed?.error || "This set lists no models.")}</div>`;
        return;
      }
      flyout.innerHTML = `
        <div class="library-models-hint">${escapeHtml(set.id)} · ${escapeHtml(set.title)}: ${files.length} model${files.length === 1 ? "" : "s"}</div>
        <input type="search" class="library-models-search" placeholder="Filter by name or key" aria-label="Filter models" />
        <div class="library-models-list">${modelSetListMarkup(listed.groups)}</div>
      `;
      wireList(flyout, set.id, { onFile, close });
    });
  }
  group.hidden = false;
}
