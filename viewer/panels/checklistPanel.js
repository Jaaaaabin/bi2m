import { Color } from "three";
import {
  clearIntentHighlights,
  clearReferForViewer,
  referByGuids,
  resolveGuidIndex,
} from "../highlighting.js";
import { computeBuildingBoundingBox, computeGuidsBoundingBox, fitCameraToScope, fitCameraToWholeModel } from "../cameraViews.js";
import { applyViewerTransparency, getTransparencyValue, setTransparencyValue } from "../transparency.js";
import { enqueueViewerWork, setCameraScope } from "../viewerRegistry.js";

export const CHECKLIST_DEMOS = new Map([
  ["0001", { fileName: "0001.ifc", fileKey: "aead491da195f61a" }],
  ["0002", { fileName: "0002.ifc", fileKey: "7f1323ec04b84cce" }],
  ["0003", { fileName: "0003.ifc", fileKey: "48612c4f5540e122" }],
  ["0004", { fileName: "0004.ifc", fileKey: "1232da3bdc45ab49" }],
  ["0005", { fileName: "0005.ifc", fileKey: "e5000409c3115a4c" }],
]);

export async function loadChecklistAudit(fileKey) {
  const demo = [...CHECKLIST_DEMOS].find(([, entry]) => entry.fileKey === fileKey);
  if (!demo) return null;
  const [modelNumber] = demo;
  const response = await fetch(`./res/checks/${modelNumber}.json`);
  if (!response.ok) throw new Error(`检查结果加载失败（${response.status}）`);
  const audit = await response.json();
  if (audit.fileKey !== fileKey) throw new Error("检查结果与当前模型不匹配。");
  return audit;
}

const VERDICT = {
  fail: "不符合",
  pass: "符合",
};

function el(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content) node.textContent = content;
  return node;
}

function button(text, action) {
  const node = el("button", "", text);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

function resultCard(result, definition, active, onSelect) {
  const card = el("article", "viewer-check-card");
  const select = button(`${result.id} · ${definition.title}`, onSelect);
  select.setAttribute("aria-pressed", String(active));
  card.append(select);
  const verdict = VERDICT[result.status];
  if (verdict) card.append(el("span", `viewer-check-status is-${result.status}`, verdict));
  card.append(el("p", "viewer-check-result", result.result));
  const details = el("details");
  details.open = active;
  details.append(el("summary", "", "查看判断依据与原书出处"));
  const fields = el("dl");
  const sources = definition.sources.map(([page, section]) => `p.${page} · ${section}`).join(" / ");
  for (const [label, value] of [
    ["对象角色", result.role],
    ["模型证据", result.evidence],
    ["书中依据", `${definition.basis} ${sources}`],
  ]) {
    fields.append(el("dt", "", label), el("dd", "", value));
  }
  details.append(fields);
  card.append(details);
  return card;
}

export async function createChecklistPanel(viewer, model, audit) {
  const { container, world, hider, highlighter } = viewer;
  const components = world.components;
  const targetStyle = "checklist-target";
  const contextStyle = "checklist-context";
  if (!highlighter.colors.has(targetStyle)) {
    highlighter.add(targetStyle, new Color("#e8a317"));
    highlighter.add(contextStyle, new Color("#2f7fd6"));
  }
  const panel = el("aside", "viewer-check-panel");
  panel.setAttribute("aria-label", "IFC 检查结果");
  const select = el("select");
  select.setAttribute("aria-label", "检查对象");
  audit.elements.forEach((element, index) => {
    const option = el("option", "", `${element.label} · ${element.storey ?? element.ifcClass}`);
    option.value = String(index);
    select.append(option);
  });

  let index = 0;
  let active = null;
  let showReview = false;
  let showWholeModel = false;
  let hasShownWholeModel = false;
  let version = 0;
  const nav = el("div", "viewer-check-nav");
  const prev = button("上一个", () => pick(index - 1));
  const next = button("下一个", () => pick(index + 1));
  nav.append(prev, select, next);
  select.addEventListener("change", () => pick(Number(select.value)));
  const onlyTarget = button("仅看当前构件", () => {
    showWholeModel = false;
    pick(index);
  });
  const wholeModel = button("显示整个模型", () => {
    showWholeModel = !showWholeModel;
    pick(index, active);
  });
  const viewButtons = el("div", "viewer-check-view-buttons");
  viewButtons.append(onlyTarget, wholeModel);
  const location = el("p", "viewer-check-location");
  const viewStatus = el("p", "viewer-check-view-status");
  viewStatus.setAttribute("aria-live", "polite");
  const parameters = el("section", "viewer-check-parameters");
  const parameterRows = el("dl");
  parameters.append(el("h3", "", "当前构件参数"), parameterRows);
  const cards = el("div", "viewer-check-cards");
  const review = button("", () => {
    showReview = !showReview;
    const selected = audit.elements[index].checks.find(check => check.id === active);
    if (!showReview && selected && !VERDICT[selected.status]) {
      pick(index);
      return;
    }
    render();
  });
  const reviewCards = el("div", "viewer-check-cards");
  const header = el("header", "viewer-check-header");
  header.append(el("h2", "", `检查结果 · ${audit.model}`), nav, location, viewButtons, viewStatus);
  panel.append(header, parameters, cards, review, reviewCards);
  container.querySelector(".viewer-row").prepend(panel);

  function pick(nextIndex, checkId = null) {
    if (nextIndex !== index) panel.scrollTop = 0;
    index = nextIndex;
    active = checkId;
    render();
    const element = audit.elements[index];
    const selected = element.checks.find(check => check.id === active);
    const geometryGuids = element.geometryGuids ?? [element.guid];
    const context = selected?.context.filter(guid => !geometryGuids.includes(guid)) ?? [];
    const current = ++version;
    viewStatus.textContent = "正在定位构件…";
    return enqueueViewerWork(viewer, async () => {
      if (!panel.isConnected || current !== version) return;
      const guidIndex = await resolveGuidIndex(model);
      if (!panel.isConnected || current !== version) return;
      const targetGuids = geometryGuids.filter(guid => guidIndex.has(guid));
      if (!targetGuids.length) {
        viewStatus.textContent = "Viewer 中未找到该构件的可显示几何。";
        return;
      }
      const contextGuids = context.filter(guid => guidIndex.has(guid));
      const guids = [...targetGuids, ...contextGuids];
      const ids = guids.map(guid => guidIndex.get(guid).expressID);
      clearReferForViewer(world, { resetTransparency: false });
      highlighter.clear("select");
      clearIntentHighlights(components);
      viewer.checklistIsolated = !showWholeModel;
      if (showWholeModel) hider.set(true);
      else hider.isolate(model.getFragmentMap(ids));
      const box = showWholeModel
        ? computeBuildingBoundingBox(components, viewer.classifier, model)
        : await computeGuidsBoundingBox(components, model, guids);
      if (!panel.isConnected || current !== version) return;
      highlighter.clear(contextStyle);
      await highlighter.highlightByID(targetStyle, model.getFragmentMap(ids.slice(0, targetGuids.length)), true, false);
      if (contextGuids.length) {
        await highlighter.highlightByID(contextStyle, model.getFragmentMap(ids.slice(targetGuids.length)), false, false);
      }
      if (!panel.isConnected || current !== version) return;
      if (showWholeModel) {
        await referByGuids(model, world, targetGuids, { transparency: null });
        if (!panel.isConnected || current !== version) return;
        if (!hasShownWholeModel && getTransparencyValue() === 0) setTransparencyValue(75);
        else applyViewerTransparency(viewer, getTransparencyValue());
        hasShownWholeModel = true;
        if (box) await fitCameraToWholeModel(world, box);
      } else {
        applyViewerTransparency(viewer, 0);
        if (box) {
          setCameraScope(world, { box, guids, model });
          await fitCameraToScope(world, box, { context: 0 });
        }
      }
      if (!panel.isConnected || current !== version) return;
      viewStatus.textContent = showWholeModel
        ? "橙色构件保持不透明。用左侧滑杆调整其余模型的透明度。"
        : active
        ? `橙色为当前构件，蓝色为本项可定位的关联构件（${contextGuids.length} / ${context.length}）。`
        : "橙色为当前构件。点检查项可显示关联构件。";
    }).catch(error => {
      if (panel.isConnected && current === version) viewStatus.textContent = `定位失败：${error.message}`;
    });
  }

  function render() {
    const element = audit.elements[index];
    select.value = String(index);
    prev.disabled = index === 0;
    next.disabled = index === audit.elements.length - 1;
    onlyTarget.disabled = active === null && !showWholeModel;
    wholeModel.textContent = showWholeModel ? "收起整个模型" : "显示整个模型";
    wholeModel.setAttribute("aria-pressed", String(showWholeModel));
    location.textContent = `${index + 1} / ${audit.elements.length} · ${element.ifcClass} #${element.step} · ${element.guid}`;
    const values = Object.entries(element.parameters ?? {});
    parameters.hidden = values.length === 0;
    parameterRows.replaceChildren(...values.flatMap(([label, value]) => [
      el("dt", "", label),
      el("dd", "", value),
    ]));
    const checked = element.checks.filter(check => VERDICT[check.status]);
    const pending = element.checks.filter(check => !VERDICT[check.status] && check.status !== "na");
    const makeCard = check => resultCard(check, audit.checks[check.id], active === check.id,
      () => pick(index, active === check.id ? null : check.id));
    cards.replaceChildren(...(checked.length ? checked.map(makeCard) : [el("p", "", "当前构件暂无可判定的检查结果。")]));
    review.hidden = pending.length === 0;
    review.setAttribute("aria-expanded", String(showReview && pending.length > 0));
    review.textContent = `${showReview ? "收起" : "查看"}人工核对项（${pending.length}）`;
    reviewCards.hidden = !showReview || pending.length === 0;
    reviewCards.replaceChildren(...(reviewCards.hidden ? [] : pending.map(makeCard)));
  }

  await pick(0);
  return panel;
}
