const kinds = {
  text: "文字",
  href: "链接",
  src: "图片地址",
  title: "标题属性",
  alt: "替代文本",
  datetime: "日期属性",
  content: "内容属性",
};
function fieldLine(value = { Name: "", Selector: "", Kind: "text" }) {
  if ($("fields").children.length >= 16) return notify("最多 16 列");
  const row = el("div", "", "fieldLine");
  const label = el("input", ""),
    query = el("input", ""),
    type = el("select", "");
  label.placeholder = "列名";
  label.maxLength = 40;
  label.value = value.Name;
  query.placeholder = "列选择器，留空取当前行";
  query.value = value.Selector;
  for (const [key, title] of Object.entries(kinds))
    type.add(new Option(title, key));
  type.value = value.Kind;
  row.read = () => ({
    Name: label.value.trim(),
    Selector: query.value.trim(),
    Kind: type.value,
  });
  row.append(
    label,
    type,
    btn("移除", () => row.remove()),
    query,
  );
  $("fields").append(row);
}
function rule() {
  return {
    Selector: $("selector").value.trim(),
    Fields: [...$("fields").children].map((x) => x.read()),
  };
}
function validateRule(x) {
  if (
    !x ||
    typeof x.Selector !== "string" ||
    !Array.isArray(x.Fields) ||
    x.Fields.length > 16 ||
    !x.Fields.every(
      (f) =>
        f &&
        typeof f.Name === "string" &&
        typeof f.Selector === "string" &&
        typeof f.Kind === "string" &&
        Object.hasOwn(kinds, f.Kind),
    )
  )
    throw Error("不是有效的摘星提取规则");
}
function restoreRule(x) {
  validateRule(x);
  $("selector").value = x.Selector;
  $("fields").replaceChildren();
  for (const f of x.Fields) fieldLine(f);
}
$("addColumn").onclick = () => fieldLine();
$("example").onclick = () =>
  restoreRule({
    Selector: "article",
    Fields: [
      { Name: "标题", Selector: "h2", Kind: "text" },
      { Name: "链接", Selector: "a", Kind: "href" },
      { Name: "时间", Selector: "time", Kind: "datetime" },
    ],
  });
$("ruleSave").onclick = () =>
  save(
    new Blob([JSON.stringify(rule(), null, 2)], { type: "application/json" }),
    "摘星-提取规则.json",
  );
$("ruleFile").onchange = async (e) => {
  const f = e.target.files[0];
  e.target.value = "";
  if (!f) return;
  if (f.size > 65536) return notify("规则文件不能超过 64 KiB");
  try {
    restoreRule(JSON.parse(await f.text()));
    notify("已载入提取规则");
  } catch (err) {
    notify("规则文件无效，请使用摘星导出的 JSON");
  }
};
function allRows(allowEmpty = false) {
  const pages = tasks.filter((t) => t.doc?.Rows?.length);
  if (!allowEmpty && !pages.length) throw Error("没有已提取的数据行");
  const names = ["来源页面", "来源地址", "原始行号"],
    index = new Map();
  const result = [];
  for (const t of pages) {
    const d = t.doc;
    for (const [i, row] of d.Rows.entries()) {
      const a = [d.Title, t.file ? t.name : d.URL, String(i + 1)];
      row.forEach((v, j) => {
        const label = d.Headers?.[j] || "列" + (j + 1);
        const key = (d.Headers?.length ? "field/" : "generic/") + label;
        if (!index.has(key)) {
          let unique = label;
          for (let n = 2; names.includes(unique); n++)
            unique = label + " (" + n + ")";
          index.set(key, names.length);
          names.push(unique);
        }
        a[index.get(key)] = v;
      });
      result.push(a);
      if (result.length * names.length > 1500000)
        throw Error("合计超过 150 万个单元格，请分批导出");
    }
  }
  return [names, ...result.map((a) => names.map((_, j) => a[j] ?? ""))];
}
function allResources(allowEmpty = false) {
  const seen = new Map();
  for (const t of tasks)
    if (t.doc)
      for (const i of t.doc.Items) {
        if (!seen.has(i.URL)) seen.set(i.URL, { item: i, refs: new Set() });
        seen.get(i.URL).refs.add(t.file ? t.name : t.doc.URL);
      }
  if (!allowEmpty && !seen.size) throw Error("本批没有可以导出的资源");
  return [
    ["类型", "名称", "地址", "来源数", "来源"],
    ...[...seen.values()].map(({ item, refs }) => [
      item.Kind,
      item.Name,
      item.URL,
      refs.size,
      [...refs].join(" | "),
    ]),
  ];
}
$("allRows").onclick = async () => csv(allRows(), "摘星-合并数据.csv");
$("allResources").onclick = async () =>
  csv(allResources(), "摘星-去重资源.csv");
$("xlsx").onclick = async () => {
  if (busy || pack) return notify("请等待当前任务完成");
  if (!tasks.length) return notify("请先导入页面");
  busy = true;
  controls(true);
  stop = false;
  ctrl = new AbortController();
  $("stop").hidden = false;
  try {
    const Summary = [
      ["页面", "来源地址", "处理结果", "数据行数", "资源数"],
      ...tasks.map((t) => [
        t.doc?.Title || t.name,
        t.file ? t.name : t.doc?.URL || t.url,
        t.warning || t.state,
        String(t.doc?.Rows.length ?? 0),
        String(t.doc?.Items.length ?? 0),
      ]),
    ];
    const Data = allRows(true);
    const Resources = allResources(true).map((r) => r.map(String));
    notify("正在生成 Excel 工作簿…");
    const blob = await api(
      "workbook",
      { Summary, Data, Resources },
      "blob",
      ctrl.signal,
    );
    if (!stop) {
      save(blob, "摘星-采集结果.xlsx");
      notify(
        "已生成工作簿，共 " +
          (Data.length - 1) +
          " 行数据、" +
          (Resources.length - 1) +
          " 项资源",
      );
    }
  } catch (e) {
    notify(stop ? "已取消导出" : e.message);
  } finally {
    busy = false;
    controls(false);
    $("stop").hidden = true;
    renderQueue();
  }
};
