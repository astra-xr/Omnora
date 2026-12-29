const assert = require("node:assert/strict"),
  test = require("node:test"),
  match = require("../ui/match.js");
const list = [
  { Name: "甲", Hash: "1", Size: 7 },
  { Name: "乙", Hash: "1", Size: 7 },
  { Name: "丙", Hash: "2", Size: 7 },
];
const file = (name) => ({ name, size: 7 });
test("优先保留同名同内容副本，重复内容不能重复计入", () => {
  const r = match(
    list,
    [file("改名"), file("乙"), file("多出")],
    ["1", "1", "1"],
  );
  assert.deepEqual(r.matches, [
    ["乙", "乙"],
    ["改名", "甲"],
  ]);
  assert.deepEqual(r.remaining, [list[2]]);
  assert.equal(r.misses[0][0].name, "多出");
});
test("无法读取、同名不同内容、长度错误都不能通过", () => {
  const r = match(
    list,
    [file("乙"), file("丙"), { name: "甲", size: 3 }],
    [null, "3", "1"],
  );
  assert.equal(r.remaining.length, 3);
  assert.equal(r.misses.length, 3);
});
