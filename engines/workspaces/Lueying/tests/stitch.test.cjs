const assert = require("node:assert/strict"),
  test = require("node:test"),
  layout = require("../ui/stitch-core.js");
const image = (width, height, top = 0, bottom = 0) => ({
  image: { width, height },
  top,
  bottom,
});
test("不同宽度按原始分辨率对齐，扣除顶部和底部", () => {
  const images = [image(201, 210, 10, 5), image(100, 120, 20, 5)];
  const result = layout(images, "center");
  assert.equal(result.height, 290);
  assert.equal(result.width, 201);
  assert.equal(result.strips[1].y, 195);
  assert.equal(result.strips[1].x, 50);
  assert.equal(layout(images, "right").strips[1].x, 101);
});
test("拒绝空拼接、越界及异常尺寸", () => {
  for (const a of [
    [],
    [image(1, 10, 10)],
    [image(1, 10, 1, 9)],
    [image(1, 10, NaN)],
    [image(2, 10, 0, -1)],
    [image(10, 32001)],
    [image(10000, 5000)],
  ])
    assert.throws(() => layout(a, "left"));
});
