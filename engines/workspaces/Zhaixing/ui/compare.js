let changeRows = [];
function showChanges() {
  const table = $("diffRows");
  table.replaceChildren();
  const subset = changeRows.filter(
    ([kind, op]) =>
      (!$("diffKind").value || kind === $("diffKind").value) &&
      (!$("diffOp").value || op === $("diffOp").value),
  );
  $("saveDiff").disabled = !subset.length;
  const n = (op) => changeRows.filter((r) => r[1] === op).length;
  $("diffInfo").textContent = changeRows.length
    ? "新增 " +
      n("新增") +
      " · 修改 " +
      n("修改") +
      " · 移除 " +
      n("移除") +
      "　筛选后 " +
      subset.length +
      " 项" +
      (subset.length > 200 ? "，预览前 200 项" : "")
    : "未发现内容变化";
  if (!subset.length) return;
  const t = el("table", ""),
    h = el("tr", "");
  for (const title of ["类别", "变化", "对比版本", "当前版本"])
    h.append(el("th", title));
  t.append(h);
  for (const row of subset.slice(0, 200)) {
    const tr = el("tr", "");
    for (const value of row)
      tr.append(
        el(
          "td",
          value.length > 1200 ? value.slice(0, 1200) + "…" : value || "—",
        ),
      );
    t.append(tr);
  }
  table.append(t);
}
function compareNow() {
  if (!selected?.doc) return;
  const before = selected.baseline || selected.previous;
  changeRows = [];
  $("diffTools").hidden = !before;
  $("unpinDiff").hidden = !selected.baseline;
  $("diffRows").replaceChildren();
  $("diffInfo").textContent = "";
  if (!before) {
    $("diffBase").textContent =
      "还没有对比版本。重新提取成功后可与上次结果比较，也可以选用其他任务或载入快照。";
    return;
  }
  $("diffBase").textContent =
    (selected.baseline ? "固定对比版本 · " : "上次提取 · ") +
    before.source +
    " · " +
    before.at;
  const after = Changes.snapshot(selected);
  const col = $("diffKey");
  col.replaceChildren(new Option("按整行比较", "-1"));
  if (JSON.stringify(before.Headers) === JSON.stringify(after.Headers)) {
    after.Headers.forEach((h, i) =>
      col.add(new Option("按「" + h + "」匹配", String(i))),
    );
  }
  if ([...col.options].some((o) => o.value === selected.compareKey))
    col.value = selected.compareKey;
  changeRows = Changes.diff(before, after, Number(col.value));
  showChanges();
}
function refreshCompare() {
  const list = $("otherDoc");
  list.replaceChildren(new Option("选择其他任务作对比", ""));
  for (const [i, t] of tasks.entries())
    if (t.doc && t !== selected)
      list.add(new Option(i + 1 + " · " + t.name, String(i)));
  list.disabled = busy || list.options.length === 1;
  compareNow();
}
$("otherDoc").onchange = () => {
  const val = $("otherDoc").value;
  if (val === "") return;
  selected.baseline = Changes.snapshot(tasks[Number(val)]);
  refreshCompare();
};
$("pinDiff").onclick = () => {
  selected.baseline = Changes.snapshot(selected);
  refreshCompare();
};
$("unpinDiff").onclick = () => {
  delete selected.baseline;
  refreshCompare();
};
$("saveSnap").onclick = () => {
  const blob = new Blob([JSON.stringify(Changes.snapshot(selected))], {
    type: "application/json",
  });
  if (blob.size > 32 * 1048576)
    return notify("快照超过 32 MiB，请缩小提取范围");
  save(blob, "摘星-快照-" + Date.now() + ".json");
};
$("loadSnap").onchange = async (e) => {
  const file = e.target.files[0],
    task = selected;
  e.target.value = "";
  if (!file) return;
  if (file.size > 32 * 1048576) return notify("快照不能超过 32 MiB");
  try {
    const data = Changes.parse(await file.text());
    if (selected !== task || !tasks.includes(task) || busy)
      return notify("当前任务已变更，请重新选择快照");
    task.baseline = data;
    refreshCompare();
  } catch (e) {
    notify(
      e instanceof SyntaxError
        ? "快照不是有效的 JSON，已保留原对比版本"
        : e.message,
    );
  }
};
$("diffKey").onchange = () => {
  selected.compareKey = $("diffKey").value;
  compareNow();
};
$("diffOp").onchange = $("diffKind").onchange = showChanges;
$("saveDiff").onclick = () => {
  const rows = changeRows.filter(
    ([kind, op]) =>
      (!$("diffKind").value || kind === $("diffKind").value) &&
      (!$("diffOp").value || op === $("diffOp").value),
  );
  if (rows.length)
    csv(
      [["类别", "变化", "对比版本", "当前版本"], ...rows],
      "摘星-变化清单.csv",
    );
};
