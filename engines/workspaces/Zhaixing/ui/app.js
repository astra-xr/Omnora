let pageIndex = 0;
const pageSize = 80;
let tasks = [],
  selected = null,
  busy = false,
  ctrl,
  pack,
  stop = false;
const current = () => selected.doc,
  filename = (ext) =>
    current()
      .Title.replace(/[\\/:*?"<>|]/g, "_")
      .slice(0, 75) +
    "." +
    ext;
function textDownload(data, ext) {
  save(new Blob([data], { type: "text/plain;charset=utf-8" }), filename(ext));
}
function csv(rows, outName) {
  const data =
    "\ufeff" +
    rows
      .map((r) =>
        r
          .map((x) => {
            let t = String(x);
            if (/^[\s]*[=+@-]/.test(t)) t = "'" + t;
            return '"' + t.replaceAll('"', '""') + '"';
          })
          .join(","),
      )
      .join("\r\n");
  save(
    new Blob([data], { type: "text/csv;charset=utf-8" }),
    outName || filename("csv"),
  );
}
function renderQueue() {
  $("queue").replaceChildren();
  const done = tasks.filter((t) => t.doc).length,
    bad = tasks.filter((t) => t.error).length;
  $("stats").innerText = tasks.length
    ? "成功 " +
      done +
      " · 未完成 " +
      bad +
      " · 其余 " +
      (tasks.length - done - bad)
    : "";
  const stale = tasks.filter((t) => t.warning).length;
  if (stale) $("stats").innerText += " · 沿用原结果 " + stale;
  if (selected) {
    $("stale").hidden = !selected.warning;
    $("stale").textContent = selected.warning || "";
  }
  $("retry").hidden = busy || !bad;
  if (!tasks.length) $("queue").innerText = "暂无任务";
  for (let task of tasks) {
    let b = btn("", () => {
      if (task.doc) select(task);
      else if (!busy) {
        task.state = "等待";
        task.error = false;
        run();
      }
    });
    b.append(
      el("b", task.doc?.Title || task.name),
      el("div", task.state, task.error ? "error" : "sub"),
    );
    if (task.warning) b.append(el("div", task.warning, "error"));
    if (task === selected) b.className = "selected";
    $("queue").append(b);
  }
}
function renderRows(d, offset = 0) {
  $("rows").replaceChildren();
  if (!d.Rows.length)
    $("rows").append(
      el("p", "打开「列表与表格提取」，设置选择器后重新导入或提取。"),
    );
  else {
    let table = el("table", "");
    if (d.Headers?.length) {
      let tr = el("tr", "");
      for (const name of d.Headers) tr.append(el("th", name));
      table.append(tr);
    }
    for (let cells of d.Rows.slice(offset, offset + 250)) {
      let tr = el("tr", "");
      for (let v of cells) tr.append(el("td", v));
      table.append(tr);
    }
    const nav = el("div", "", "bar");
    nav.append(
      el(
        "small",
        "第 " +
          (offset + 1) +
          "–" +
          Math.min(offset + 250, d.Rows.length) +
          " 行 · 共 " +
          d.Rows.length +
          " 行",
        "grow",
      ),
    );
    if (offset > 0)
      nav.append(btn("上 250 行", () => renderRows(d, offset - 250)));
    if (d.Rows.length > offset + 250)
      nav.append(btn("下 250 行", () => renderRows(d, offset + 250)));
    $("rows").append(nav, table);
    $("rows").scrollTop = 0;
  }
}
function select(task) {
  selected = task;
  pageIndex = 0;
  renderReport();
  let d = task.doc;
  $("welcome").hidden = true;
  $("result").hidden = false;
  $("title").textContent = d.Title;
  $("source").textContent = d.URL || task.name;
  $("body").textContent =
    d.Text || "没有可读正文。动态网页可用浏览器保存后再导入。";
  $("b").innerText = "资源 · " + d.Items.length;
  $("d").innerText = "数据 · " + d.Rows.length;
  $("kind").replaceChildren();
  for (let k of ["全部", ...new Set(d.Items.map((i) => i.Kind))])
    $("kind").add(new Option(k, k));
  $("search").value = "";
  renderRows(d);
  renderQueue();
  renderItems();
  $(d.Rows.length ? "d" : d.Text ? "a" : "b").click();
}
for (let [id, name] of Object.entries({
  a: "article",
  b: "assets",
  d: "data",
  diff: "changes",
}))
  $(id).onclick = () => {
    if (id === "diff") refreshCompare();
    for (let k of ["a", "b", "d", "diff"])
      $(k).classList.toggle("primary", id === k);
    for (let k of ["article", "assets", "data", "changes"])
      $(k).hidden = k !== name;
  };
function controls(lock) {
  for (const name of [
    "read",
    "findOpen",
    "saveProject",
    "openProject",
    "openShortcut",
    "retry",
    "again",
    "againAll",
    "otherDoc",
    "pinDiff",
    "unpinDiff",
    "loadSnap",
    "cleanOpen",
    "xlsx",
    "allRows",
    "allResources",
    "batch",
    "local",
    "selector",
    "base",
    "ruleFile",
    "example",
    "ruleSave",
    "addColumn",
  ])
    $(name).disabled = lock;
  $("fields").inert = lock;
  if (!lock) $("otherDoc").disabled = $("otherDoc").options.length < 2;
}
async function extract(task, config, signal) {
  const html = task.file ? await task.file.text() : "";
  if (task.file && !html) throw Error("空文件");
  if (signal.aborted) throw Error("已停止");
  return api("read", { URL: task.url, HTML: html, ...config }, "json", signal);
}
async function reextract(list, batch) {
  if (busy || pack) return notify("请等待当前任务完成");
  if (!list.length) return notify("还没有可重新提取的页面");
  const config = rule(),
    base = $("base").value.trim();
  busy = true;
  controls(true);
  $("stop").hidden = false;
  stop = false;
  let updated = 0,
    failed = 0,
    reason = "";
  try {
    for (const task of list) {
      if (stop) break;
      const previous = task.state;
      task.state = "正在重新提取…";
      renderQueue();
      ctrl = new AbortController();
      try {
        const source = task.file ? { ...task, url: base } : task;
        const doc = await extract(source, config, ctrl.signal);
        if (stop) {
          task.state = previous;
          break;
        }
        const picked = new Set([...task.picked].map((i) => i.URL));
        task.url = source.url;
        task.previous = Changes.snapshot(task);
        task.readAt = new Date().toLocaleString("zh-CN", { hour12: false });
        task.doc = doc;
        task.picked = new Set(doc.Items.filter((i) => picked.has(i.URL)));
        task.failed = [];
        task.report = "";
        task.warning = "";
        task.state =
          doc.Items.length + " 个资源 · " + doc.Rows.length + " 行数据";
        updated++;
        if (task === selected) {
          const viewing = !$("changes").hidden;
          select(task);
          if (viewing) $("diff").click();
        }
      } catch (e) {
        task.state = previous;
        if (stop) break;
        failed++;
        reason = e.message;
        task.warning = "已保留原结果 · " + reason;
      }
    }
  } finally {
    busy = false;
    controls(false);
    $("stop").hidden = true;
    renderQueue();
    if (selected && !$("changes").hidden) refreshCompare();
  }
  if (!batch && !updated)
    return notify((stop ? "已停止" : reason) + "，已保留原结果");
  notify(
    (stop ? "已停止，" : "") +
      "已更新 " +
      updated +
      " 页，失败 " +
      failed +
      " 页，未处理 " +
      (list.length - updated - failed) +
      " 页" +
      (failed ? "。失败页面已保留原结果" : ""),
  );
}
$("again").onclick = () => reextract(selected ? [selected] : [], false);
$("againAll").onclick = () =>
  reextract(
    tasks.filter((t) => t.doc),
    true,
  );
async function run() {
  if (busy) return;
  busy = true;
  stop = false;
  $("stop").hidden = false;
  controls(true);
  const config = rule();
  try {
    for (let task of tasks) {
      if (task.state !== "等待") continue;
      if (stop) {
        task.state = "已停止，点击重试";
        task.error = true;
        continue;
      }
      ctrl = new AbortController();
      task.error = false;
      task.state = "正在读取…";
      renderQueue();
      try {
        task.doc = await extract(task, config, ctrl.signal);
        task.readAt = new Date().toLocaleString("zh-CN", { hour12: false });
        task.state =
          task.doc.Items.length +
          " 个资源 · " +
          task.doc.Rows.length +
          " 行数据";
        if (!selected) select(task);
      } catch (e) {
        task.error = true;
        task.state = (stop ? "已停止" : e.message) + " · 点击重试";
      }
      renderQueue();
    }
  } finally {
    busy = false;
    $("stop").hidden = true;
    controls(false);
    renderQueue();
    if (selected && !$("changes").hidden) refreshCompare();
  }
}
$("retry").onclick = () => {
  if (busy) return;
  for (const t of tasks)
    if (t.error) {
      t.error = false;
      t.state = "等待";
    }
  run();
};
function normalize(raw) {
  try {
    let u = new URL(raw);
    u.hash = "";
    return u.href;
  } catch {
    return raw;
  }
}
function add(name, url, file) {
  if (tasks.length >= 30) throw Error("每批最多 30 页，请先清空已完成的任务");
  tasks.push({ name, url, file, state: "等待", picked: new Set() });
}
$("read").onclick = () => {
  let input = $("urls").value.trim().split(/\s+/).filter(Boolean);
  let existing = new Set(tasks.filter((t) => !t.file).map((t) => t.url));
  let links = [...new Set(input.map(normalize))].filter(
    (u) => !existing.has(u),
  );
  if (input.length && !links.length) return notify("这些网址已在任务列表中");
  if (input.length > links.length)
    notify("已跳过 " + (input.length - links.length) + " 个重复网址");
  if (!links.length) return notify("请先粘贴网址");
  if (links.length + tasks.length > 30) return notify("每批最多 30 页");
  for (let u of links) add(u, u);
  run();
};
$("local").onchange = (e) => {
  for (let f of e.target.files) {
    if (f.size > 12 * 1048576) {
      notify("文件超过 12 MB，已跳过");
      continue;
    }
    if (tasks.length >= 30) {
      notify("已达到 30 页上限");
      break;
    }
    add(f.name, $("base").value.trim(), f);
  }
  e.target.value = "";
  run();
};
$("stop").onclick = () => {
  stop = true;
  ctrl?.abort();
};
$("clear").onclick = () => {
  if (busy || pack) return notify("请先停止任务");
  resetResults();
  $("projectStatus").textContent = "";
};
function resetResults() {
  $("findText").value = $("findKind").value = "";
  $("findExact").checked = false;
  changeRows = [];
  $("diffRows").replaceChildren();
  $("otherDoc").replaceChildren();
  $("diffBase").textContent = "";
  pageIndex = 0;
  $("search").value = "";
  $("kind").replaceChildren();
  $("diffOp").value = $("diffKind").value = "";
  tasks = [];
  selected = null;
  renderQueue();
  $("welcome").hidden = false;
  $("result").hidden = true;
  for (let id of ["items", "rows", "body"]) $(id).replaceChildren();
}
function filtered() {
  let q = $("search").value.toLowerCase();
  return current().Items.filter(
    (i) =>
      ($("kind").value === "全部" || i.Kind === $("kind").value) &&
      (i.Name + i.URL).toLowerCase().includes(q),
  );
}
function count() {
  $("amount").textContent =
    "匹配 " + filtered().length + " 项 · 已选 " + selected.picked.size + " 项";
}
function renderItems() {
  let view = filtered();
  $("items").replaceChildren();
  count();
  if (!view.length) $("items").append(el("div", "没有匹配的资源", "empty"));
  pageIndex = Math.min(
    pageIndex,
    Math.max(0, Math.ceil(view.length / pageSize) - 1),
  );
  $("pages").hidden = view.length <= pageSize;
  $("prev").disabled = pageIndex === 0;
  $("next").disabled = (pageIndex + 1) * pageSize >= view.length;
  $("page").innerText =
    "第 " + (pageIndex + 1) + " / " + Math.ceil(view.length / pageSize) + " 页";
  $("items").scrollTop = 0;
  for (let i of view.slice(pageIndex * pageSize, (pageIndex + 1) * pageSize)) {
    let row = el("div", "", "row"),
      label = el("label", "", "grow"),
      check = el("input", "");
    check.type = "checkbox";
    check.checked = selected.picked.has(i);
    check.onchange = () => {
      if (check.checked) selected.picked.add(i);
      else selected.picked.delete(i);
      count();
    };
    label.append(
      el("span", i.Kind + "　", "sub"),
      el("b", i.Name),
      el("div", i.URL, "sub"),
    );
    label.onclick = () => check.click();
    row.append(check, label);
    if (i.Kind === "图片") {
      let preview = btn("预览", async () => {
        preview.disabled = true;
        try {
          let pic = new Image();
          pic.className = "thumb";
          pic.onload = () => {
            URL.revokeObjectURL(pic.src);
            preview.innerText = pic.naturalWidth + " × " + pic.naturalHeight;
          };
          pic.onerror = () => {
            URL.revokeObjectURL(pic.src);
            preview.disabled = false;
            notify("无法解码图片");
          };
          pic.src = URL.createObjectURL(await api("preview", i.URL, "blob"));
          label.append(pic);
        } catch (e) {
          preview.disabled = false;
          throw e;
        }
      });
      row.append(preview);
    }
    row.append(btn("复制", () => copy(i.URL)));
    $("items").append(row);
  }
}
$("kind").onchange = $("search").oninput = () => {
  pageIndex = 0;
  renderItems();
};
$("prev").onclick = () => {
  if (pageIndex > 0) pageIndex--;
  renderItems();
};
$("next").onclick = () => {
  pageIndex++;
  renderItems();
};
$("all").onclick = () => {
  for (let i of filtered()) selected.picked.add(i);
  renderItems();
};
$("none").onclick = () => {
  selected.picked.clear();
  renderItems();
};
const chosen = () => (selected.picked.size ? [...selected.picked] : filtered());
$("links").onclick = () =>
  copy(
    chosen()
      .map((i) => i.URL)
      .join("\n"),
  );
$("listcsv").onclick = () =>
  csv([
    ["类型", "名称", "地址"],
    ...chosen().map((i) => [i.Kind, i.Name, i.URL]),
  ]);
$("csv").onclick = () => {
  const d = current();
  csv(d.Headers?.length ? [d.Headers, ...d.Rows] : d.Rows);
};
$("json").onclick = () =>
  textDownload(
    JSON.stringify(
      current().Headers?.length
        ? current().Rows.map((r) =>
            Object.fromEntries(current().Headers.map((h, i) => [h, r[i]])),
          )
        : current().Rows,
      null,
      2,
    ),
    "json",
  );
$("txt").onclick = () => textDownload(current().Text, "txt");
$("md").onclick = () => textDownload(current().Markdown, "md");
$("pdf").onclick = () => window.print();
$("copy").onclick = () => copy(current().Text);
function renderReport() {
  const t = selected;
  $("report").hidden = !t?.report;
  $("reportText").innerText = t?.report || "";
  $("retryPack").hidden = !!pack || !t?.failed?.length;
}
$("archive").onclick = () => makeZip([...selected.picked], false);
$("retryPack").onclick = () => makeZip([...selected.failed], true);
async function makeZip(items, retry) {
  if (pack) return;
  if (busy) return notify("请等待本轮提取完成");
  if (items.length > 100) return notify("请选择 100 项以内的资源");
  let name = filename("zip"),
    task = selected,
    id = crypto.randomUUID();
  const controller = (pack = new AbortController());
  $("cancel").hidden = false;
  $("archive").disabled = true;
  task.report = "正在准备 " + items.length + " 个资源…";
  renderReport();
  let ticking = false;
  let timer = setInterval(async () => {
    if (ticking) return;
    ticking = true;
    try {
      let s = await api("zipStatus?id=" + id);
      if (pack === controller && s.Total) {
        task.report =
          "正在处理 " + s.Done + " / " + s.Total + " · 失败 " + s.Failed;
        renderReport();
      }
    } catch {
    } finally {
      ticking = false;
    }
  }, 600);
  try {
    let res = await fetch("/api/zip?id=" + id, {
      method: "POST",
      headers: { "X-Session": key },
      body: JSON.stringify({ ...task.doc, Rows: [], Items: items }),
      signal: controller.signal,
    });
    if (!res.ok) throw Error((await res.text()).trim());
    const blob = await res.blob();
    task.failed = (res.headers.get("X-Failed-Items") || "")
      .split(",")
      .filter(Boolean)
      .map((i) => items[Number(i)]);
    task.report =
      "已生成离线包 · 资源成功 " +
      (items.length - task.failed.length) +
      " 项，失败 " +
      task.failed.length +
      " 项";
    if (task.failed.length) task.report += "。具体原因见 report.txt。";
    save(blob, retry ? name.slice(0, -4) + "-补充.zip" : name);
    notify(task.report);
  } catch (e) {
    task.report = controller.signal.aborted
      ? "已取消打包，原选择已保留"
      : e.message;
    notify(task.report);
  } finally {
    clearInterval(timer);
    pack = null;
    $("cancel").hidden = true;
    $("archive").disabled = false;
    renderReport();
  }
}
$("cancel").onclick = () => pack?.abort();
$("batch").onclick = async () => {
  const docs = tasks.filter((t) => t.doc).map((t) => t.doc);
  if (!docs.length) return notify("尚无成功任务");
  let b = await api(
    "batch",
    docs.map((d) => ({
      Title: d.Title,
      URL: d.URL,
      Text: d.Text,
      Markdown: d.Markdown,
    })),
    "blob",
  );
  save(b, "摘星-文章合集.zip");
};
