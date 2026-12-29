const assert = require("node:assert/strict"),
  test = require("node:test"),
  { parse, diff } = require("../ui/delta.js");
const sample = {
  format: "Zhaixing/1",
  Title: "标题",
  source: "a",
  at: "",
  Text: "红\n蓝\n红",
  Items: [{ Name: "旧标题", Kind: "链接", URL: "https://example.org/" }],
  Rows: [
    ["1", "A"],
    ["1", "A"],
    ["2", "B"],
  ],
  Headers: ["编号", "描述"],
};
test("换序及相同重复行不产生差异", () => {
  assert.deepEqual(
    diff(sample, {
      ...sample,
      Text: "红\n红\n蓝",
      Rows: [...sample.Rows].reverse(),
    }),
    [],
  );
});
test("保留重复条目的数量变化", () => {
  const rows = diff(sample, {
    ...sample,
    Rows: sample.Rows.slice(1),
    Text: "红\n蓝",
  });
  assert.deepEqual(
    rows.map((r) => r.slice(0, 2)),
    [
      ["正文", "移除"],
      ["数据", "移除"],
    ],
  );
});
test("指定唯一编号后展示为修改，重名键不强行对应", () => {
  const changed = {
    ...sample,
    Rows: [
      ["1", "C"],
      ["1", "D"],
      ["2", "E"],
    ],
  };
  const rows = diff(sample, changed, 0);
  assert.equal(rows.length, 5);
  assert.deepEqual(
    rows.filter((r) => r[1] === "修改"),
    [["数据", "修改", "2 | B", "2 | E"]],
  );
});
test("资源改名按地址对齐", () => {
  assert.equal(
    diff(sample, {
      ...sample,
      Items: [{ ...sample.Items[0], Name: "新标题" }],
    })[0][1],
    "修改",
  );
});
test("快照格式检查", () => {
  assert.deepEqual(parse(JSON.stringify(sample)), sample);
  for (const bad of [
    null,
    { ...sample, Rows: [[{}]] },
    { ...sample, Items: [{}] },
    { ...sample, Text: 12 },
  ]) {
    assert.throws(() => parse(JSON.stringify(bad)));
  }
});
