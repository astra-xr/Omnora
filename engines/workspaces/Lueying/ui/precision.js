const stage = $("stage"),
  steps = [0.05, 0.1, 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4, 6, 8];
let magnification = null,
  viewScale = 1,
  holding = false,
  drag = null;
const numbers = new WeakMap();
function positionView(scale, anchor) {
  if (!current) return;
  const st = stage.getBoundingClientRect(),
    old = c.getBoundingClientRect();
  const px = anchor?.clientX ?? st.left + stage.clientWidth / 2,
    py = anchor?.clientY ?? st.top + stage.clientHeight / 2;
  const u = (px - old.left) / old.width,
    v = (py - old.top) / old.height;
  magnification = scale;
  viewScale =
    scale ??
    Math.min(
      1,
      (stage.clientWidth - 28) / c.width,
      (stage.clientHeight - 28) / c.height,
    );
  c.style.width = c.width * viewScale + "px";
  c.style.height = c.height * viewScale + "px";
  c.style.imageRendering = viewScale >= 3 ? "pixelated" : "auto";
  const rect = c.getBoundingClientRect();
  if (scale === null) {
    stage.scrollTop = stage.scrollLeft = 0;
  } else if (old.width && old.height) {
    stage.scrollLeft += rect.left + u * rect.width - px;
    stage.scrollTop += rect.top + v * rect.height - py;
  }
  $("zoomLevel").textContent = Math.round(viewScale * 100) + "%";
  $("zoomOut").disabled = viewScale <= steps[0];
  $("zoomIn").disabled = viewScale >= 8;
}
function zoom(dir, anchor) {
  if (!current || start || drag) return;
  const target =
    dir > 0
      ? steps.find((v) => v > viewScale + 0.001)
      : steps
          .slice()
          .reverse()
          .find((v) => v < viewScale - 0.001);
  if (target) positionView(target, anchor);
}
$("zoomIn").onclick = () => zoom(1);
$("zoomOut").onclick = () => zoom(-1);
$("actual").onclick = () => positionView(1);
$("fitView").onclick = () => positionView(null);
stage.addEventListener(
  "wheel",
  (e) => {
    if (!current || !e.ctrlKey) return;
    e.preventDefault();
    zoom(e.deltaY < 0 ? 1 : -1, e);
  },
  { passive: false },
);
window.addEventListener("load", () =>
  new ResizeObserver(() => {
    if (current && magnification === null) positionView(null);
  }).observe(stage),
);
function resetBounds() {
  for (const [name, n] of Object.entries({
    leftPx: 0,
    topPx: 0,
    cutWidth: c.width,
    cutHeight: c.height,
  }))
    $(name).value = n;
}
function cropExact() {
  if (!current) return notify("请先截图或导入图片");
  const [x, y, w, h] = ["leftPx", "topPx", "cutWidth", "cutHeight"].map(
    (k) => $(k).valueAsNumber,
  );
  if (![x, y, w, h].every(Number.isInteger) || x < 0 || y < 0 || w < 1 || h < 1)
    return notify("坐标需为非负整数，宽高需为正整数");
  if (x + w > c.width || y + h > c.height)
    return notify("选区超出 " + c.width + " × " + c.height + " 像素的画布");
  if (w === c.width && h === c.height) return notify("当前选区已是完整画布");
  const piece = g.getImageData(x, y, w, h);
  fit(w, h);
  g.putImageData(piece, 0, 0);
  remember();
  positionView(null);
}
$("cropApply").onclick = cropExact;
$("cropReset").onclick = resetBounds;
function cancelMark() {
  if (start && current) {
    start = null;
    g.putImageData(current, 0, 0);
  }
  drag = null;
  stage.classList.remove("moving");
}
function overField(e) {
  return ["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(e.target.tagName);
}
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    cancelMark();
    return;
  }
  if (overField(e) && !(e.target.tagName === "BUTTON" && c.matches(":hover")))
    return;
  if (e.code === "Space" && current && !start) {
    e.preventDefault();
    holding = true;
    stage.classList.add("hand");
  }
});
document.addEventListener("keyup", (e) => {
  if (e.code === "Space") {
    holding = false;
    stage.classList.remove("hand");
  }
});
window.addEventListener("blur", () => {
  holding = false;
  stage.classList.remove("hand");
  cancelMark();
});
function inspect(e) {
  const r = c.getBoundingClientRect();
  const x = Math.min(
    c.width - 1,
    Math.max(0, Math.floor(((e.clientX - r.left) * c.width) / r.width)),
  );
  const y = Math.min(
    c.height - 1,
    Math.max(0, Math.floor(((e.clientY - r.top) * c.height) / r.height)),
  );
  const rgba = current.data.subarray(
    (y * c.width + x) * 4,
    (y * c.width + x) * 4 + 4,
  );
  const hex =
    "#" +
    Array.from(rgba.slice(0, 3), (v) => v.toString(16).padStart(2, "0"))
      .join("")
      .toUpperCase();
  $("cursorInfo").textContent =
    "X " +
    x +
    "   Y " +
    y +
    "   " +
    hex +
    (rgba[3] < 255
      ? " · 透明度 " + Math.round(100 * (1 - rgba[3] / 255)) + "%"
      : "");
  return hex;
}
function startViewGesture(e) {
  if (holding || e.button === 1 || mode === "移动") {
    e.preventDefault();
    drag = {
      x: e.clientX,
      y: e.clientY,
      l: stage.scrollLeft,
      t: stage.scrollTop,
      pid: e.pointerId,
    };
    stage.classList.add("moving");
    c.setPointerCapture(e.pointerId);
    return true;
  }
  if (mode === "取色") {
    const color = inspect(e);
    $("color").value = color;
    copy(color);
    return true;
  }
  return false;
}
function moveView(e) {
  if (!drag) return false;
  if (drag.pid === e.pointerId) {
    stage.scrollLeft = drag.l + drag.x - e.clientX;
    stage.scrollTop = drag.t + drag.y - e.clientY;
  }
  return true;
}
