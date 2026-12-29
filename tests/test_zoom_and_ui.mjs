import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const buildUiPath = path.resolve(
  path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1")),
  "..",
  "skills",
  "latex-studio",
  "scripts",
  "build_ui.py",
);

function extractZoomHelpers() {
  const src = fs.readFileSync(buildUiPath, "utf8");
  const start = src.indexOf("// ZOOM_MATH_START");
  const end = src.indexOf("// ZOOM_MATH_END");
  assert.ok(start >= 0 && end > start, "Expected ZOOM_MATH_START / ZOOM_MATH_END markers in build_ui.py");
  const code = src.slice(start, end);
  return new Function(`${code}\nreturn { clampZoom, normalizeWheelZoomDelta, computeAnchoredZoomScroll };`)();
}

test("clampZoom restricts zoom safely to 20..300", () => {
  const { clampZoom } = extractZoomHelpers();
  assert.equal(clampZoom(5), 20);
  assert.equal(clampZoom(450), 300);
  assert.equal(clampZoom(125.4), 125.4);
  assert.equal(clampZoom(NaN), 100);
});

test("normalizeWheelZoomDelta gives smooth pinch deltas and crisp wheel steps", () => {
  const { normalizeWheelZoomDelta } = extractZoomHelpers();
  const pinchIn = normalizeWheelZoomDelta(-10);
  assert.ok(pinchIn > 0 && pinchIn < 6, `expected smooth pinch-in delta, got ${pinchIn}`);
  const pinchOut = normalizeWheelZoomDelta(10);
  assert.ok(pinchOut < 0 && pinchOut > -6, `expected smooth pinch-out delta, got ${pinchOut}`);
  const wheelIn = normalizeWheelZoomDelta(-120);
  assert.equal(wheelIn, 6);
  const wheelOut = normalizeWheelZoomDelta(120);
  assert.equal(wheelOut, -6);
});

test("computeAnchoredZoomScroll keeps cursor point locked during zoom in/out", () => {
  const { computeAnchoredZoomScroll } = extractZoomHelpers();
  // Page starts at left=100, top=50, width=600, height=800; cursor at (400, 450) -> (u=0.5, v=0.5)
  // After 2x zoom: width=1200, height=1600, still starting at left=100, top=50 before scroll adjust
  const rectBefore = { left: 100, top: 50, width: 600, height: 800 };
  const rectAfter = { left: 100, top: 50, width: 1200, height: 1600 };
  const next = computeAnchoredZoomScroll({
    rectBefore,
    rectAfter,
    anchorX: 400,
    anchorY: 450,
    scrollLeft: 0,
    scrollTop: 0,
  });
  // New anchor point without scroll is (100+600, 50+800) = (700, 850); shift by (+300, +400)
  assert.equal(Math.round(next.scrollLeft), 300);
  assert.equal(Math.round(next.scrollTop), 400);

  // Zero-rect safety -> no NaN
  const safe = computeAnchoredZoomScroll({
    rectBefore: { left: 0, top: 0, width: 0, height: 0 },
    rectAfter: { left: 0, top: 0, width: 0, height: 0 },
    anchorX: 100,
    anchorY: 100,
    scrollLeft: 20,
    scrollTop: 40,
  });
  assert.equal(safe.scrollLeft, 20);
  assert.equal(safe.scrollTop, 40);
});

test("Yjs diff helpers compute minimal edit and shift cursor cleanly", () => {
  const src = fs.readFileSync(buildUiPath, "utf8");
  const m1 = src.match(/function computeMinimalTextDiff[\s\S]*?\n    \}/);
  const m2 = src.match(/function adjustSelectionForDiff[\s\S]*?\n    \}/);
  assert.ok(m1 && m2, "Expected Yjs diff helpers in build_ui.py");
  const { computeMinimalTextDiff, adjustSelectionForDiff } = new Function(`${m1[0]}\n${m2[0]}\nreturn { computeMinimalTextDiff, adjustSelectionForDiff };`)();

  assert.equal(computeMinimalTextDiff("hello", "hello"), null);
  const dIns = computeMinimalTextDiff("hello world", "hello brave world");
  assert.deepEqual(dIns, { index: 6, deleteCount: 0, insertText: "brave " });
  // Cursor after insert shifts right by 6
  assert.deepEqual(adjustSelectionForDiff(11, 11, dIns), [17, 17]);
  // Cursor before insert stays put
  assert.deepEqual(adjustSelectionForDiff(3, 5, dIns), [3, 5]);

  const dDel = computeMinimalTextDiff("abcdef", "af");
  assert.deepEqual(dDel, { index: 1, deleteCount: 4, insertText: "" });
  assert.deepEqual(adjustSelectionForDiff(6, 6, dDel), [2, 2]);
});

test("build_ui.py removes known regression bugs (YText, eagerCount, Koyeb worker copy)", () => {
  const src = fs.readFileSync(buildUiPath, "utf8");
  assert.equal(src.includes("new yjsModule.YText()"), false, "Must use deterministic doc.getText('file:...')");
  assert.equal(src.includes("eagerCount"), false, "Must not reference undefined eagerCount");
  assert.equal(src.includes("Koyeb worker"), false, "Copy should reference cloud compile worker");
  assert.equal(src.includes("function isReadOnlyViewer()"), true);
});
