// A result represents one title, line, resource or row. All queries are literal.
function findPattern(query, sensitive) {
  const q = query.trim();
  if (!q || q.length > 128) throw Error("请输入 1 到 128 个字符");
  return new RegExp(
    q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"),
    sensitive ? "u" : "iu",
  );
}
function* searchable(doc, scope) {
  if (!scope || scope === "标题")
    yield { kind: "标题", index: 0, value: doc.Title };
  if (!scope || scope === "正文") {
    let offset = 0,
      index = 0;
    while (offset < doc.Text.length) {
      const end = doc.Text.indexOf("\n", offset);
      yield {
        kind: "正文",
        index: index++,
        offset,
        value: doc.Text.slice(offset, end < 0 ? undefined : end),
      };
      if (end < 0) break;
      offset = end + 1;
    }
  }
  if (!scope || scope === "资源") {
    for (const [index, item] of doc.Items.entries())
      yield {
        kind: "资源",
        index,
        value: [item.Kind, item.Name, item.URL].join(" · "),
      };
  }
  if (!scope || scope === "数据") {
    for (const [index, row] of doc.Rows.entries())
      yield { kind: "数据", index, value: row.join(" | ") };
  }
}
function findHit(record, pattern) {
  const match = pattern.exec(record.value);
  if (!match) return null;
  const i = match.index,
    j = i + match[0].length;
  const before =
    (i > 54 ? "…" : "") + record.value.slice(Math.max(0, i - 54), i);
  const after =
    record.value.slice(j, j + 96) + (j + 96 < record.value.length ? "…" : "");
  return {
    kind: record.kind,
    index: record.index,
    at: (record.offset || 0) + i,
    before,
    word: match[0],
    after,
  };
}
if (typeof module !== "undefined")
  module.exports = { findPattern, searchable, findHit };
