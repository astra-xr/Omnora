(() => {
  const box = $("cleanBox"),
    form = $("cleanForm"),
    stats = $("cleanStats");
  let rows = [],
    indices = [],
    page = 0,
    id = 0,
    worker,
    timer,
    exporting,
    summary = "",
    limit = 30;
  const value = (k) => $("clean" + k).value;
  let fields = [],
    layout = null,
    loadId = 0;
  function refreshLayout() {
    if (!rows.length) return;
    try {
      layout = exportLayout(rows[0], fields);
      $("layoutStatus").textContent =
        "已选 " + (layout.ids.length - 3) + " / " + fields.length + " 列数据";
      $("layoutStatus").classList.remove("error");
    } catch (e) {
      layout = null;
      $("layoutStatus").textContent = e.message;
      $("layoutStatus").classList.add("error");
    }
    $("layoutSave").disabled = !layout;
    draw();
  }
  function renderFields() {
    const list = $("layoutList");
    list.replaceChildren();
    const fragment = document.createDocumentFragment();
    fields.forEach((f, i) => {
      const name = rows[0][f.id],
        row = el("div", "", "layoutField"),
        label = el("label", ""),
        box = el("input", ""),
        alias = el("input", "");
      box.type = "checkbox";
      box.checked = f.show;
      label.append(box, el("span", name));
      alias.placeholder = "导出列名（可选）";
      alias.ariaLabel = name + " 的导出列名";
      alias.value = f.alias;
      alias.maxLength = 80;
      alias.disabled = !f.show;
      box.onchange = () => {
        alias.disabled = !box.checked;
        f.show = box.checked;
        refreshLayout();
      };
      alias.oninput = () => {
        f.alias = alias.value;
        refreshLayout();
      };
      row.append(label, alias);
      for (const d of [-1, 1]) {
        const move = btn(d < 0 ? "上移" : "下移", () => {
          const scroll = list.scrollTop;
          fields.splice(i, 1);
          fields.splice(i + d, 0, f);
          renderFields();
          list.scrollTop = scroll;
          list.children[i + d].scrollIntoView({ block: "nearest" });
        });
        move.disabled = !fields[i + d];
        move.title = move.textContent + name;
        row.append(move);
      }
      fragment.append(row);
    });
    list.append(fragment);
    refreshLayout();
  }
  function resetFields() {
    fields = rows[0]
      .slice(3)
      .map((_, i) => ({ id: i + 3, alias: "", show: true }));
    $("layoutNote").textContent = "";
    renderFields();
  }
  $("layoutAll").onclick = () => {
    for (const f of fields) f.show = true;
    renderFields();
  };
  $("layoutNone").onclick = () => {
    for (const f of fields) f.show = false;
    renderFields();
  };
  $("layoutDefault").onclick = resetFields;
  $("layoutSave").onclick = () => {
    try {
      const p = encodeLayout(rows[0], fields, readRules());
      const blob = new Blob([JSON.stringify(p, null, 2)], {
        type: "application/json",
      });
      if (blob.size > 1048576) throw Error("方案超过 1 MiB，请减少导出列数");
      save(blob, "摘星-整理方案.json");
      $("layoutNote").textContent =
        "已导出方案，内含列名及筛选条件，不含数据行。";
    } catch (e) {
      $("layoutNote").textContent = e.message;
    }
  };
  $("layoutLoad").onchange = async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    const token = ++loadId;
    try {
      if (file.size > 1048576) throw Error("方案超过 1 MiB，无法读取");
      const text = await file.text();
      if (token !== loadId || !box.open || exporting) return;
      const parsed = decodeLayout(JSON.parse(text), rows[0]),
        r = parsed.rules;
      fields = parsed.fields;
      $("cleanColumn").value = r.column;
      $("cleanKey").value = r.key;
      $("cleanSort").value = r.sort;
      $("cleanKeep").value = r.last ? "last" : "first";
      $("cleanOrder").value = r.desc ? "desc" : "asc";
      $("cleanMode").value = r.mode;
      $("cleanFold").checked = r.fold;
      $("cleanText").value = r.query;
      apply();
      renderFields();
      $("layoutNote").textContent =
        "已载入方案，仅输出方案内勾选的数据列和三列来源。";
    } catch (e) {
      if (token === loadId)
        $("layoutNote").textContent =
          e instanceof SyntaxError
            ? "文件不是有效的 JSON，已保留原设置"
            : e.message;
    }
  };

  $("layoutToggle").onclick = () => {
    $("layoutPanel").hidden = !$("layoutPanel").hidden;
    $("layoutToggle").setAttribute(
      "aria-expanded",
      String(!$("layoutPanel").hidden),
    );
  };
  function actions() {
    $("cleanCSV").disabled = $("cleanExcel").disabled =
      !!exporting || !indices.length || !layout;
    $("cleanBack").disabled = page === 0;
    $("cleanNext").disabled = (page + 1) * limit >= indices.length;
    $("layoutTools").inert = form.inert = !!exporting;
    $("cleanReset").disabled = !!exporting;
  }
  function draw() {
    const table = $("cleanTable");
    table.replaceChildren();
    const preview = $("cleanPreview");
    preview.scrollTop = 0;
    const end = Math.min(indices.length, (page + 1) * limit);
    if (indices.length && layout) {
      const row = table.createTHead().insertRow();
      for (const h of layout.names) row.append(el("th", h));
      const body = table.createTBody();
      for (const i of indices.subarray(page * limit, end)) {
        const tr = body.insertRow();
        for (const col of layout.ids) {
          const cell = rows[i][col];
          const td = tr.insertCell();
          td.textContent = cell.length > 350 ? cell.slice(0, 350) + "…" : cell;
        }
      }
    }
    $("cleanPage").textContent = indices.length
      ? "第 " +
        (page + 1) +
        " / " +
        Math.ceil(indices.length / limit) +
        " 页 · 长文本仅预览前 350 字"
      : "";
    actions();
  }
  function readRules() {
    return {
      column: +value("Column"),
      mode: value("Mode"),
      query: value("Text"),
      key: +value("Key"),
      last: value("Keep") === "last",
      fold: $("cleanFold").checked,
      sort: +value("Sort"),
      desc: value("Order") === "desc",
    };
  }
  function apply() {
    const current = ++id;
    clearTimeout(timer);
    const rules = readRules();
    $("cleanText").disabled = ["empty", "filled"].includes(rules.mode);
    $("cleanKeep").disabled = rules.key === -2;
    $("cleanOrder").disabled = rules.sort < 0;
    stats.textContent = "正在整理…";
    indices = [];
    page = 0;
    draw();
    timer = setTimeout(() => worker?.postMessage({ id: current, rules }), 120);
  }
  function options(select, defaults) {
    select.replaceChildren();
    const add = (label, v) => select.add(new Option(label, String(v)));
    for (const [label, v] of defaults) add(label, v);
    rows[0].forEach(add);
  }
  $("cleanOpen").onclick = () => {
    if (busy || pack) return notify("请等待当前任务完成");
    try {
      rows = allRows();
      limit = Math.max(1, Math.min(30, Math.floor(2000 / rows[0].length)));
      options($("cleanColumn"), [["全部数据列", -1]]);
      options($("cleanKey"), [
        ["不去重", -2],
        ["整行数据", -1],
      ]);
      options($("cleanSort"), [["原始顺序", -1]]);
      form.reset();
      resetFields();
      worker = new Worker("clean-worker.js");
      worker.onmessage = ({ data }) => {
        if (data.id !== id) return;
        if (data.error) {
          stats.textContent = data.error;
          return;
        }
        indices = data.indices;
        summary =
          "原始 " +
          (rows.length - 1) +
          " · 匹配 " +
          data.matched +
          " · 去重移除 " +
          (data.matched - indices.length) +
          " · 剩余 " +
          indices.length +
          " 行";
        stats.textContent = summary;
        draw();
      };
      worker.onerror = (e) => {
        e.preventDefault();
        stats.textContent = "整理失败，请关闭后重试或减少页面数量";
      };
      worker.postMessage({ table: rows });
      box.showModal();
      apply();
    } catch (e) {
      worker?.terminate();
      rows = [];
      notify(e.message);
    }
  };
  form.onsubmit = (e) => e.preventDefault();
  form.oninput = apply;
  $("cleanReset").onclick = () => {
    form.reset();
    apply();
  };
  $("cleanClose").onclick = () => box.close();
  box.onclose = () => {
    id++;
    loadId++;
    fields = [];
    layout = null;
    $("layoutList").replaceChildren();
    $("layoutPanel").hidden = true;
    $("layoutToggle").setAttribute("aria-expanded", "false");
    clearTimeout(timer);
    worker?.terminate();
    worker = null;
    exporting?.abort();
    exporting = null;
    indices = [];
    rows = [];
    page = 0;
    draw();
    form.reset();
    for (const k of ["Column", "Key", "Sort"]) $("clean" + k).replaceChildren();
  };
  $("cleanBack").onclick = () => {
    page--;
    draw();
  };
  $("cleanNext").onclick = () => {
    page++;
    draw();
  };
  function output() {
    const data = [layout.names];
    for (const index of indices)
      data.push(layout.ids.map((i) => rows[index][i]));
    return data;
  }
  $("cleanCSV").onclick = () => {
    try {
      csv(output(), "摘星-整理结果.csv");
    } catch (e) {
      stats.textContent = e.message;
    }
  };
  $("cleanExcel").onclick = async () => {
    const job = (exporting = new AbortController());
    stats.textContent = "正在生成工作簿…";
    actions();
    try {
      const Data = output(),
        sources = new Map();
      for (const i of indices) {
        const [name, url] = rows[i],
          k = JSON.stringify([name, url]);
        if (!sources.has(k)) sources.set(k, [name, url, "已整理", 0]);
        sources.get(k)[3]++;
      }
      const Summary = [["页面", "来源地址", "处理结果", "数据行数"]];
      for (const [name, url, state, n] of sources.values())
        Summary.push([name, url, state, String(n)]);
      const blob = await api(
        "workbook",
        { Summary, Data, Filtered: true },
        "blob",
        job.signal,
      );
      if (exporting === job) {
        save(blob, "摘星-整理结果.xlsx");
        stats.textContent = summary;
      }
    } catch (e) {
      if (exporting === job) stats.textContent = e.message;
    } finally {
      if (exporting === job) {
        exporting = null;
        actions();
      }
    }
  };
})();
