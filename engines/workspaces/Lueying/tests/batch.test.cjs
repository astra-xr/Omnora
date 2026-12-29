const assert = require("node:assert/strict"),
  test = require("node:test"),
  { batchBounds, batchFilename } = require("../ui/batch-core.js");
const img = { width: 1920, height: 1080 };
test("先裁剪后等比缩小", () => {
  assert.deepEqual(
    batchBounds(img, { rect: [20, 25, 1200, 600], limit: 800 }),
    { x: 20, y: 25, w: 1200, h: 600, W: 800, H: 400 },
  );
});
test("小图不放大，极窄长图至少保留一个像素", () => {
  assert.equal(batchBounds(img, { limit: 3840 }).W, 1920);
  assert.equal(batchBounds({ width: 1, height: 16000 }, { limit: 800 }).W, 1);
  assert.throws(() => batchBounds(img, { rect: [2, 10, 1920, 800] }));
});
test("批量名称无目录且重试沿用原编号", () => {
  const item = { id: 4, file: { name: "../测试.png" } };
  const name = batchFilename(item, "jpeg");
  assert.match(name, /^004-.*测试\.jpeg$/);
  assert.ok(!name.includes("/"));
});
