// ======== Global Transparency Slider ========
// The shared slider controls background model materials. Refer can set its
// starting value without importing the viewer orchestrator.

import { viewerData } from "./viewerRegistry.js";
import { log } from "./debug.js";

// Live percentage readout + a filled track (via a --_fill custom property the
// CSS gradient reads - see .styled-range in style.css) instead of the old
// static "0% ... 100%" end labels that never reflected the actual value.
const transparencySlider = /** @type {HTMLInputElement} */ (
  document.getElementById("global-opacity-slider")
);
const transparencyValueLabel = document.getElementById("transparency-value");

function updateTransparencyUI(value) {
  transparencyValueLabel.textContent = `${value}%`;
  transparencySlider.style.setProperty("--_fill", `${value}%`);
  // The slider is vertical and 32px of sidebar has no room for the word
  // "Transparency" (2026-09-24), so the tooltip carries it - the same thing
  // the camera panel's Context slider does for the same reason. The visible
  // caption is the percentage under the track.
  transparencySlider.title = `Transparency ${value}% · 0% at the bottom`;
}

updateTransparencyUI(transparencySlider.value);

// Referred items live in independent meshes outside fragments.groups.
// Applying background opacity here leaves those items opaque.
export function applyViewerTransparency(entry, value) {
  const opacity = 1 - value / 100;
  for (const group of entry.fragments.groups.values()) {
    for (const fragment of group.items) {
      const mesh = fragment.mesh;
      if (!mesh) continue;
      const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      for (const mat of materials) {
        if (!mat) continue;
        mat.transparent = opacity < 1;
        mat.opacity = opacity;
        mat.needsUpdate = true;
      }
    }
  }
}

export function applyTransparencyValue(value) {
  updateTransparencyUI(value);
  log(`🔧 Global transparency adjusted to ${value}%`);
  for (const entry of viewerData) {
    applyViewerTransparency(entry, entry.checklistIsolated ? 0 : value);
  }
}

export function getTransparencyValue() {
  return Number(transparencySlider.value);
}

export function setTransparencyValue(value) {
  transparencySlider.value = value;
  applyTransparencyValue(value);
}

transparencySlider.addEventListener("input", () => {
  applyTransparencyValue(parseInt(transparencySlider.value, 10));
});
