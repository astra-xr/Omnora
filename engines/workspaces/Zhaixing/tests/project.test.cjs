const test = require("node:test"),
  assert = require("node:assert/strict");
const { saveProject, readProject } = require("../ui/project-core.js");
const config = { rule: { Selector: "", Fields: [] }, urls: "", base: "" };
const view = {
  tab: "a",
  kind: "",
  search: "",
  diffKind: "",
  diffOp: "",
  page: 0,
};
const read = (s) => readProject(s, () => {}, JSON.parse);
test("本地源文件无损恢复，勾选及重试项引用恢复后的资源", async () => {
  const item = { URL: "https://example.org/0", Kind: "链接", Name: "中文" };
  const task = {
    name: "甲.html",
    url: "",
    state: "成功",
    file: new File([new Uint8Array([0, 255, 1])], "甲.html"),
    doc: {
      Title: "甲",
      Text: "文章",
      Markdown: "# 甲",
      URL: "",
      Headers: null,
      Rows: [],
      Items: [item],
    },
    picked: new Set([item]),
    failed: [item],
  };
  const data = await saveProject([task], task, config, view);
  const t = read(await data.text()).selected;
  assert.deepEqual(
    [...new Uint8Array(await t.file.arrayBuffer())],
    [0, 255, 1],
  );
  assert.ok(t.picked.has(t.doc.Items[0]));
  assert.equal(t.failed[0], t.doc.Items[0]);
});
test("仅失败任务可以恢复，未知版本及异常索引拒绝", async () => {
  const task = {
    name: "无效网址",
    url: "bad",
    state: "地址格式有误",
    picked: new Set(),
  };
  const raw = await (await saveProject([task], null, config, view)).text();
  assert.ok(read(raw).tasks[0].error);
  const obj = JSON.parse(raw);
  for (const patch of [
    { format: "unknown" },
    { selected: 1 },
    { pages: [] },
    { pages: Array(31).fill(obj.pages[0]) },
    { pages: [{ ...obj.pages[0], file: "!" }] },
  ]) {
    assert.throws(() => read(JSON.stringify({ ...obj, ...patch })));
  }
});
