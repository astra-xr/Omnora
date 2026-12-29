// Build a full-resolution layout once, then use it for preview and final output.
function stitchLayout(items, align) {
  if (!items.length) throw Error("请添加截图");
  const width = Math.max(...items.map((t) => t.image.width));
  let height = 0;
  const strips = items.map(({ image, top, bottom }, index) => {
    if (
      ![top, bottom].every((v) => Number.isInteger(v) && v >= 0) ||
      top + bottom >= image.height
    )
      throw Error(
        "第 " + (index + 1) + " 张需保留至少 1 行，裁剪值应为非负整数",
      );
    const x = Math.floor(
      (width - image.width) * ({ left: 0, center: 0.5, right: 1 }[align] ?? 0),
    );
    const h = image.height - top - bottom;
    const strip = { x, y: height, top, h, image };
    height += h;
    return strip;
  });
  if (width > 32000 || height > 32000 || width * height > 40000000)
    throw Error("拼接结果过大，请减少图片或增加裁剪量");
  return { width, height, strips };
}
if (typeof module !== "undefined") module.exports = stitchLayout;
