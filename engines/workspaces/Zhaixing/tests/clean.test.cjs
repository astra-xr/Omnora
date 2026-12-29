const arrange = require("../ui/clean-worker.js"),
  test = require("node:test"),
  assert = require("node:assert/strict");
const data = [
  ["来源", "地址", "原始行号", "标题", "链接"],
  ["A", "a", "1", "第10条", "aB"],
  ["B", "b", "1", "第2条", "AB "],
  ["C", "c", "5", "第10条", "aB"],
  ["D", "d", "1", "第4条", ""],
  ["E", "e", "2", "第8条", " "],
];
const rows = (o) => [...arrange(data, o).indices];
test("跨页整行去重忽略来源，单字段空值保留", () => {
  assert.deepEqual(rows({ key: -1 }), [1, 2, 4, 5]);
  assert.deepEqual(rows({ key: 4, last: true, fold: true }), [3, 4, 5]);
  assert.deepEqual(rows({ key: 4 }), [1, 2, 4, 5]);
});
test("先筛选再去重，保留来源且不改原序", () => {
  assert.deepEqual(rows({ column: 0, mode: "is", query: "C", key: -1 }), [3]);
  assert.deepEqual(rows({ mode: "not", query: "10" }), [2, 4, 5]);
  assert.deepEqual(rows({ column: 4, mode: "empty" }), [4, 5]);
  assert.deepEqual(rows({ column: 4, mode: "filled" }), [1, 2, 3]);
  assert.deepEqual(rows({ query: "C" }), []);
  assert.deepEqual(rows({}), [1, 2, 3, 4, 5]);
});
test("自然排序稳定，降序时空值仍在末尾", () => {
  assert.deepEqual(rows({ sort: 3 }), [2, 4, 5, 1, 3]);
  assert.deepEqual(rows({ sort: 4, fold: true, desc: true }), [1, 2, 3, 4, 5]);
});
test("整行键不会因文字分隔符而碰撞", () => {
  const t = [data[0], ["a", "a", "1", "a|b", "c"], ["a", "a", "2", "a", "b|c"]];
  assert.equal(arrange(t, { key: -1 }).indices.length, 2);
});
