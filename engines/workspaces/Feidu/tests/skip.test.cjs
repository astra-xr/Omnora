const test = require("node:test"),
  assert = require("node:assert/strict"),
  find = require("../ui/skip.js");
const f = { From: "电脑", Size: 1, Name: "甲", Hash: "a".repeat(64) };
test("只核对同一端已完成的等长等内容文件", () => {
  assert.equal(find([f], "电脑", 1, f.Hash), f);
  for (const args of [
    ["设备", 1, f.Hash],
    ["电脑", 2, f.Hash],
    ["电脑", 1, "b".repeat(64)],
  ])
    assert.equal(find([f], ...args), undefined);
});
test("空共享或缺少校验值时不跳过", () => {
  assert.equal(find(null, "电脑", 1, f.Hash), undefined);
  assert.equal(find([{ ...f, Hash: "" }], "电脑", 1, ""), undefined);
});
