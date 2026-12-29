// Keep rules keyed by header text, not by the input order of a new batch.
function exportLayout(headers, fields) {
  const active = fields.filter((f) => f.show);
  if (!active.length) throw Error("至少选择一列数据");
  const names = headers.slice(0, 3),
    seen = new Set(names),
    ids = [0, 1, 2];
  for (const f of active) {
    const label = f.alias.trim() || headers[f.id];
    if (seen.has(label)) throw Error("导出列名重复，请修改「" + label + "」");
    seen.add(label);
    ids.push(f.id);
    names.push(label);
  }
  return { names, ids };
}
function encodeLayout(headers, fields, rules) {
  exportLayout(headers, fields);
  const ref = (i) => (i < 0 ? i : headers[i]);
  return {
    type: "zhaixing.layout",
    version: 1,
    rules: {
      ...rules,
      column: ref(rules.column),
      key: ref(rules.key),
      sort: ref(rules.sort),
    },
    columns: fields
      .filter((f) => f.show)
      .map((f) => ({ source: headers[f.id], alias: f.alias.trim() })),
  };
}
function decodeLayout(input, headers) {
  const invalid = () => {
    throw Error("整理方案无效，请选择摘星导出的方案 JSON");
  };
  if (
    input?.type !== "zhaixing.layout" ||
    input.version !== 1 ||
    !Array.isArray(input.columns) ||
    !input.columns.length ||
    !input.rules
  )
    invalid();
  const lookup = new Map(headers.map((h, i) => [h, i]));
  const resolve = (v, allowed) => {
    if (allowed.includes(v)) return v;
    if (typeof v !== "string") invalid();
    if (!lookup.has(v))
      throw Error("缺少列「" + v.slice(0, 100) + "」，已保留原设置");
    return lookup.get(v);
  };
  const { column, mode, query, fold, key, last, sort, desc } = input.rules;
  if (
    !["has", "not", "is", "empty", "filled"].includes(mode) ||
    typeof query !== "string" ||
    query.length > 512 ||
    /[\r\n]/.test(query) ||
    [fold, last, desc].some((v) => typeof v !== "boolean")
  )
    invalid();
  const rules = {
    column: resolve(column, [-1]),
    key: resolve(key, [-2, -1]),
    sort: resolve(sort, [-1]),
    mode,
    query,
    fold,
    last,
    desc,
  };
  const used = new Set(),
    fields = [];
  for (const col of input.columns) {
    const id = resolve(col?.source, []);
    if (
      id < 3 ||
      used.has(id) ||
      typeof col.alias !== "string" ||
      col.alias.length > 80 ||
      /[\r\n\t]/.test(col.alias)
    )
      invalid();
    used.add(id);
    fields.push({ id, alias: col.alias, show: true });
  }
  for (let id = 3; id < headers.length; id++)
    if (!used.has(id)) fields.push({ id, alias: "", show: false });
  exportLayout(headers, fields);
  return { rules, fields };
}
if (typeof module !== "undefined")
  module.exports = { exportLayout, encodeLayout, decodeLayout };
