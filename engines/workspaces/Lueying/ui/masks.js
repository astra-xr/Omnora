// Use normalized output coordinates so a region transfers to different resolutions.
function maskRect(a, b, color) {
  if (
    ![...a, ...b].every(Number.isFinite) ||
    !["#000000", "#ffffff", "#666666"].includes(color)
  )
    throw Error("遮挡区域或颜色无效");
  const lo = (x, y) => Math.max(0, Math.min(x, y)),
    hi = (x, y) => Math.min(1, Math.max(x, y));
  const left = lo(a[0], b[0]),
    right = hi(a[0], b[0]),
    top = lo(a[1], b[1]),
    bottom = hi(a[1], b[1]);
  return left < right && top < bottom
    ? { left, right, top, bottom, color }
    : null;
}
function coverPixels(r, w, h) {
  const x = Math.floor(r.left * w),
    y = Math.floor(r.top * h);
  return [x, y, Math.ceil(r.right * w) - x, Math.ceil(r.bottom * h) - y];
}
function paintMasks(ctx, rects) {
  ctx.save();
  for (const r of rects) {
    ctx.fillStyle = r.color;
    ctx.fillRect(...coverPixels(r, ctx.canvas.width, ctx.canvas.height));
  }
  ctx.restore();
}
function createMaskEditor(convert, refresh) {
  const dialog = $("maskDialog"),
    canvas = $("maskCanvas"),
    ctx = canvas.getContext("2d");
  let saved = [],
    draft = [],
    image = null,
    drag = null,
    revision = 0;
  function redraw(extra) {
    if (!image) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    paintMasks(ctx, extra ? [...draft, extra] : draft);
    $("maskCount").textContent = draft.length + " / 30 个区域";
    $("maskUndo").disabled = $("maskRemove").disabled = !draft.length;
  }
  function apply(rects) {
    saved = rects;
    $("maskSummary").textContent = saved.length
      ? "已设置 " + saved.length + " 处遮挡 · 请逐张核对位置"
      : "未设置遮挡";
    $("maskClear").hidden = !saved.length;
  }
  function point(e) {
    const r = canvas.getBoundingClientRect();
    return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height];
  }
  canvas.onpointerdown = (e) => {
    if (!image || drag || e.button !== 0 || draft.length >= 30) return;
    e.preventDefault();
    drag = { id: e.pointerId, origin: point(e), color: $("maskColor").value };
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (drag?.id === e.pointerId)
      redraw(maskRect(drag.origin, point(e), drag.color));
  };
  canvas.onpointerup = (e) => {
    if (drag?.id !== e.pointerId) return;
    const rect = maskRect(drag.origin, point(e), drag.color);
    drag = null;
    if (rect) draft.push(rect);
    redraw();
  };
  canvas.onlostpointercapture = canvas.onpointercancel = (e) => {
    if (drag?.id === e.pointerId) {
      drag = null;
      redraw();
    }
  };
  $("maskUndo").onclick = () => {
    draft.pop();
    redraw();
  };
  $("maskRemove").onclick = () => {
    draft = [];
    redraw();
  };
  $("maskClear").onclick = () => {
    apply([]);
    refresh();
  };
  $("maskApply").onclick = () => {
    if (!image || drag) return;
    if (!saved.length && draft.length) $("maskAnon").checked = true;
    apply(draft.slice());
    dialog.close();
    refresh();
  };
  $("maskCancel").onclick = () => dialog.close();
  dialog.onkeydown = (e) => {
    e.stopPropagation();
    if (e.ctrlKey && e.key === "z") {
      e.preventDefault();
      $("maskUndo").click();
    }
    if (e.ctrlKey && e.key === "s") e.preventDefault();
  };
  dialog.onpaste = dialog.ondrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
  };
  dialog.onclose = () => {
    revision++;
    drag = null;
    draft = [];
    image?.close();
    image = null;
    canvas.width = canvas.height = 1;
  };
  async function open(file, options) {
    const request = ++revision;
    draft = saved.slice();
    $("maskApply").disabled =
      $("maskUndo").disabled =
      $("maskRemove").disabled =
        true;
    $("maskCount").textContent = "正在准备预览…";
    canvas.hidden = true;
    dialog.showModal();
    try {
      const { blob, W, H } = await convert(file, { ...options, masks: [] });
      if (request !== revision || !dialog.open) return;
      const bitmap = await createImageBitmap(blob);
      if (request !== revision || !dialog.open) {
        bitmap.close();
        return;
      }
      image = bitmap;
      const scale = Math.min(1800 / W, 1200 / H, 4);
      canvas.width = Math.max(1, Math.round(scale * W));
      canvas.height = Math.max(1, Math.round(scale * H));
      canvas.hidden = false;
      redraw();
      $("maskApply").disabled = false;
    } catch (e) {
      if (request === revision) $("maskCount").textContent = e.message;
    }
  }
  return { open, reset: () => apply([]), snapshot: () => saved.slice() };
}
if (typeof module !== "undefined")
  module.exports = { maskRect, coverPixels, paintMasks };
