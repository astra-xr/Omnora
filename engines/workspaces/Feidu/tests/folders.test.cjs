const test = require("node:test"),
  assert = require("node:assert/strict");
const {
  folderSlice,
  closestFolder,
  readDropped,
  uploadPath,
} = require("../ui/folders.js");
const files = ["图/a", "图/甲/a", "图/甲/b", "图2/c", "a"].map(
  (Relative, i) => ({ Relative, Size: i + 1 }),
);
test("目录匹配按路径段区分，求和包含子目录", () => {
  const v = folderSlice(files, "图");
  assert.equal(v.all.length, 3);
  assert.equal(v.groups[0].bytes, 5);
  assert.deepEqual(v.direct, [files[0]]);
  assert.equal(closestFolder(files, "图/失效/分组"), "图");
  assert.equal(closestFolder(files, "其它"), "");
});
const entry = (name) => ({
  name,
  isFile: true,
  file: (resolve) => resolve({ name }),
});
function folder(name, ...parts) {
  return {
    name,
    isDirectory: true,
    createReader: () => ({ readEntries: (ok) => ok(parts.shift() || []) }),
  };
}
test("拖入目录会读完多批内容并保留同名文件", async () => {
  const dir = folder("图", [entry("a")], [folder("甲", [entry("a")])]);
  const data = await readDropped([dir], new AbortController().signal, () => {});
  assert.deepEqual(data.map(uploadPath), ["图/a", "图/甲/a"]);
});
test("目录枚举取消和无效路径阻止整批入队", async () => {
  const c = new AbortController();
  await assert.rejects(
    readDropped([entry("a"), entry("b")], c.signal, () => c.abort()),
    { name: "AbortError" },
  );
  await assert.rejects(
    readDropped(
      [entry("图".repeat(201))],
      new AbortController().signal,
      () => {},
    ),
    /过长/,
  );
});
