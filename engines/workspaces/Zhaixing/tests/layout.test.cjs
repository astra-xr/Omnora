const test = require("node:test"),
  assert = require("node:assert/strict");
const { encodeLayout, decodeLayout, exportLayout } = require("../ui/layout.js");
const head = ["来源页面", "来源地址", "原始行号", "甲", "乙", "丙"],
  fields = [
    { id: 4, alias: "编号", show: true },
    { id: 3, alias: "", show: false },
    { id: 5, alias: "", show: true },
  ];
const rules = {
  column: 3,
  mode: "has",
  query: "甲",
  key: 4,
  last: false,
  fold: false,
  sort: 5,
  desc: true,
};
const preset = encodeLayout(head, fields, rules);
test("载入按名称映射，新增列默认不导出", () => {
  const h = [...head.slice(0, 3), "丙", "乙", "新列", "甲"];
  const result = decodeLayout(preset, h);
  assert.deepEqual(result.rules, { ...rules, column: 6, key: 4, sort: 3 });
  assert.deepEqual(exportLayout(h, result.fields), {
    ids: [0, 1, 2, 4, 3],
    names: [...head.slice(0, 3), "编号", "丙"],
  });
});
test("拒绝列名冲突、空选择及缺失列", () => {
  assert.throws(() => exportLayout(head, []), /至少/);
  assert.throws(
    () => exportLayout(head, [{ id: 3, alias: "来源地址", show: true }]),
    /重复/,
  );
  assert.throws(() => decodeLayout(preset, head.slice(0, 5)), /缺少列/);
  assert.throws(
    () =>
      decodeLayout(
        { ...preset, columns: [preset.columns[0], preset.columns[0]] },
        head,
      ),
    /无效/,
  );
});
test("无效规则不会生效，默认和整行条件可以还原", () => {
  for (const wrong of [
    { mode: "other" },
    { query: false },
    { sort: 5 },
    { fold: 0 },
    { key: -3 },
  ])
    assert.throws(() =>
      decodeLayout({ ...preset, rules: { ...preset.rules, ...wrong } }, head),
    );
  const original = { ...rules, column: -1, key: -1, sort: -1 };
  assert.deepEqual(
    decodeLayout(encodeLayout(head, fields, original), head).rules,
    original,
  );
});
