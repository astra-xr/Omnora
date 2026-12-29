const test = require("node:test"),
  assert = require("node:assert/strict");
const { maskRect, coverPixels, paintMasks } = require("../ui/masks.js");
const { batchFilename } = require("../ui/batch-core.js");
test("反向拖动按边界裁剪，向外取整覆盖所有触及的像素", () => {
  const rect = maskRect([1.2, 0.27], [0.13, -0.1], "#000000");
  assert.deepEqual(coverPixels(rect, 25, 31), [3, 0, 22, 9]);
  assert.deepEqual(coverPixels(rect, 100, 100), [13, 0, 87, 27]);
});
test("丢弃空框，阻止透明或非法遮挡", () => {
  assert.equal(maskRect([0, 0], [0, 1], "#000000"), null);
  assert.throws(() => maskRect([0, 0], [1, 1], "transparent"));
  assert.throws(() => maskRect([0, 0], [NaN, 1], "#000000"));
});
test("遮挡采用不透明色，文件名可匿名", () => {
  const ctx = {
    canvas: { width: 400, height: 500 },
    save() {},
    restore() {},
    fillRect(...args) {
      assert.equal(this.fillStyle, "#ffffff");
      assert.deepEqual(args, [0, 0, 200, 250]);
    },
  };
  paintMasks(ctx, [maskRect([0, 0], [0.5, 0.5], "#ffffff")]);
  assert.equal(
    batchFilename({ id: 7, file: { name: "私人.png" } }, "png", true),
    "007.png",
  );
});
