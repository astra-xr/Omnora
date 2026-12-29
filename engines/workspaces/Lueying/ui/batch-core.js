function batchFilename(item, fmt, anonymous = false) {
  if (anonymous) return String(item.id).padStart(3, "0") + "." + fmt;
  const name = Array.from(
    item.file.name
      .replace(/\.[^.]+$/, "")
      .replace(/[\\/:*?"<>|\x00-\x1f\u202a-\u202e]/g, "_"),
  )
    .slice(0, 64)
    .join("");
  return String(item.id).padStart(3, "0") + "-" + (name || "截图") + "." + fmt;
}

function batchBounds(img, opts) {
  const [x, y, w, h] = opts.rect || [0, 0, img.width, img.height];
  if (x + w > img.width || y + h > img.height)
    throw Error("裁剪范围超出 " + img.width + " × " + img.height + " 像素原图");
  const ratio = opts.limit ? Math.min(1, opts.limit / Math.max(w, h)) : 1;
  return {
    x,
    y,
    w,
    h,
    W: Math.max(1, Math.round(w * ratio)),
    H: Math.max(1, Math.round(h * ratio)),
  };
}
if (typeof module !== "undefined")
  module.exports = { batchBounds, batchFilename };
