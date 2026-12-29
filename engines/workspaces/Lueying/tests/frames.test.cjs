const { planFrames, frameStamp } = require("../ui/frames-core.js"),
  test = require("node:test"),
  assert = require("node:assert/strict");
test("等分和固定间隔均排除终点", () => {
  assert.deepEqual(planFrames(0.1, 1.1, 2, "count", 3), [0.1, 0.433, 0.766]);
  assert.deepEqual(planFrames(0.2, 0.5, 0.5, "step", 0.1), [0.2, 0.3, 0.4]);
  assert.deepEqual(planFrames(1, 1.1, Infinity, "step", 3), [1]);
});
test("拒绝越界、过密或超出预算的截帧任务", () => {
  for (const args of [
    [0, 1, 1, "step", NaN],
    [0, 1, 1, "step", 0.02],
    [0, 3, 2, "count", 1],
    [0, 10, 10, "count", 101],
    [0, 10, 10, "count", 1.5],
    [0, 601, Infinity, "count", 4],
  ])
    assert.throws(() => planFrames(...args));
});
test("时间标签保留毫秒", () =>
  assert.equal(frameStamp(3661.052), "01:01:01.052"));
