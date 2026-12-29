// Keep duplicates. Consume exact matches first, then pair unambiguous keys.
const Changes = (() => {
  function snapshot(task) {
    const { Title, Text, Headers, Rows, Items } = task.doc;
    return {
      format: "Zhaixing/1",
      source: task.file ? task.name : task.doc.URL || task.url,
      at: task.readAt || "",
      Title,
      Text,
      Headers: Headers || [],
      Rows,
      Items,
    };
  }
  function parse(json) {
    const d = JSON.parse(json),
      str = (x) => typeof x === "string";
    if (
      d?.format !== "Zhaixing/1" ||
      ![d.source, d.Title, d.at, d.Text].every(str) ||
      !Array.isArray(d.Headers) ||
      d.Headers.length > 16 ||
      !d.Headers.every(str) ||
      !Array.isArray(d.Rows) ||
      d.Rows.length > 5000 ||
      !d.Rows.every((r) => Array.isArray(r) && r.every(str)) ||
      !Array.isArray(d.Items) ||
      d.Items.length > 3000 ||
      !d.Items.every((i) => i && [i.Name, i.URL, i.Kind].every(str))
    )
      throw Error("快照格式无效，请选择摘星导出的 JSON 快照");
    return d;
  }
  function diff(a, b, key = -1) {
    const output = [];
    const push = (type, op, from, to) => output.push([type, op, from, to]);
    if (a.Title !== b.Title) push("标题", "修改", a.Title, b.Title);
    function compare(type, before, after, identity, display) {
      const exact = new Map(),
        taken = new Set(),
        added = [];
      for (const [i, value] of before.entries()) {
        const fingerprint = JSON.stringify(value);
        if (!exact.has(fingerprint)) exact.set(fingerprint, []);
        exact.get(fingerprint).push(i);
      }
      for (const value of after) {
        const pool = exact.get(JSON.stringify(value));
        if (pool?.length) taken.add(pool.pop());
        else added.push(value);
      }
      const removed = before.filter((_, i) => !taken.has(i));
      function unique(values) {
        const map = new Map();
        for (const v of values) {
          const id = identity(v);
          if (id) map.set(id, map.has(id) ? null : v);
        }
        return map;
      }
      const used = new Set(),
        prev = unique(removed),
        next = unique(added);
      for (const value of added) {
        const id = identity(value),
          old = prev.get(id);
        if (old && next.get(id)) {
          push(type, "修改", display(old), display(value));
          used.add(old);
        } else push(type, "新增", "", display(value));
      }
      for (const value of removed)
        if (!used.has(value)) push(type, "移除", display(value), "");
    }
    const lines = (d) =>
      d.Text.split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);
    compare(
      "正文",
      lines(a),
      lines(b),
      () => null,
      (s) => s,
    );
    const resources = (d) => d.Items.map((i) => [i.URL, i.Kind, i.Name]);
    compare(
      "资源",
      resources(a),
      resources(b),
      (v) => v[0],
      (v) => v[1] + " · " + v[2] + "\n" + v[0],
    );
    if (JSON.stringify(a.Headers) !== JSON.stringify(b.Headers))
      push("表头", "修改", a.Headers.join(" | "), b.Headers.join(" | "));
    compare(
      "数据",
      a.Rows,
      b.Rows,
      (row) => row[key],
      (row) => row.join(" | "),
    );
    return output;
  }
  return { snapshot, parse, diff };
})();
if (typeof module !== "undefined") module.exports = Changes;
