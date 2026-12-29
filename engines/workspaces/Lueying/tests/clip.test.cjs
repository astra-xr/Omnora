const assert = require("node:assert/strict"),
  test = require("node:test"),
  range = require("../ui/clip-core.js");
test("拒绝反向、非法、过短、过长、越界片段", () => {
  for (const r of [
    [1, 0],
    [0, NaN],
    [-1, 1],
    [0, Infinity],
    [0, 0.1],
    [0, 601],
    [3, 5, 4],
  ])
    assert.throws(() => range(...r));
});
test("兼容无时长索引及毫秒舍入", () => {
  assert.equal(range(2, 2.25, Infinity).length, 0.25);
  assert.equal(range(0, 600, 600).length, 600);
  assert.equal(range(0, 1.0001, 1).end, 1);
});
