const { findPattern, searchable, findHit } = require("../ui/find-core.js"),
  test = require("node:test"),
  assert = require("node:assert/strict");
const page = {
  Title: "中文标题",
  Text: "ABC\n标题 [A+].\nabc",
  Items: [{ Kind: "链接", URL: "https://test.example/", Name: "a" }],
  Rows: [["0012", "ABC"]],
};
const results = (q, kind = "", exact = false) =>
  [...searchable(page, kind)]
    .map((r) => findHit(r, findPattern(q, exact)))
    .filter(Boolean);
test("关键词按字面匹配，定位多行正文及表格", () => {
  assert.equal(results("[A+].")[0].at, 7);
  assert.equal(results("ABC").length, 3);
  assert.equal(results("ABC", "正文", true).length, 1);
  assert.equal(results("0012")[0].kind, "数据");
  assert.equal(results("test.example", "资源").length, 1);
});
test("重复关键词只列一次并限制片段长度", () => {
  const rec = {
    kind: "正文",
    value: "x".repeat(10000) + "关键词关键词" + "y".repeat(9000),
  };
  const hit = findHit(rec, findPattern("关键词"));
  assert.equal(hit.at, 10000);
  assert.ok(hit.before.length < 60 && hit.after.length < 100);
  assert.throws(() => findPattern("  "));
});
