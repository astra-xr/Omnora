const droppedPaths = new WeakMap();
function uploadPath(file) {
  return droppedPaths.get(file) || file.webkitRelativePath || "";
}
// A directory reader may return only a fraction of its entries in each call.
async function readDropped(entries, signal, progress) {
  const result = [];
  let visited = 0;
  async function walk(entry, prefix) {
    signal.throwIfAborted();
    if (++visited > 5000) throw Error("拖入的目录项超过 5000，请分批拖入");
    const path = prefix + entry.name;
    if (
      new TextEncoder().encode(path).length > 600 ||
      path.split("/").length > 16
    )
      throw Error("目录过深或路径过长，请改选子目录");
    if (entry.isFile) {
      if (result.length >= 1000)
        throw Error("一次拖入最多 1000 个文件，请分批拖入");
      const file = await new Promise((ok, fail) => entry.file(ok, fail));
      droppedPaths.set(file, path);
      result.push(file);
      progress(result.length);
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      while (true) {
        signal.throwIfAborted();
        const part = await new Promise((ok, fail) =>
          reader.readEntries(ok, fail),
        );
        if (!part.length) break;
        for (const child of part) await walk(child, path + "/");
      }
    } else throw Error("无法识别目录内容，请使用选择文件夹");
  }
  for (const entry of entries) await walk(entry, "");
  signal.throwIfAborted();
  return result;
}
function folderSlice(files, path) {
  const prefix = path ? path + "/" : "",
    direct = [],
    groups = new Map(),
    all = [];
  for (const f of files) {
    const full = f.Relative || f.Name;
    if (!full.startsWith(prefix)) continue;
    all.push(f);
    const tail = full.slice(prefix.length),
      i = tail.indexOf("/");
    if (i < 0) {
      direct.push(f);
      continue;
    }
    const name = tail.slice(0, i);
    if (!groups.has(name))
      groups.set(name, { name, path: prefix + name, items: [], bytes: 0 });
    const g = groups.get(name);
    g.items.push(f);
    g.bytes += f.Size;
  }
  return { direct, groups: [...groups.values()], all };
}
function closestFolder(files, path) {
  while (path && !files.some((f) => f.Relative?.startsWith(path + "/"))) {
    path = path.split("/").slice(0, -1).join("/");
  }
  return path;
}
if (typeof module !== "undefined")
  module.exports = { readDropped, uploadPath, folderSlice, closestFolder };
