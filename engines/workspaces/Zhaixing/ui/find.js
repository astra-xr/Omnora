(() => {
  const box = $("findBox"),
    step = 30,
    limit = 10000;
  let generation = 0,
    timer,
    page = 0,
    hits = [],
    lastQuery = "";
  function snippet(hit) {
    return hit.before + hit.word + hit.after;
  }
  function locate(hit) {
    const task = hit.task;
    box.close();
    select(task);
    let target;
    if (hit.kind === "资源") {
      $("b").click();
      pageIndex = Math.floor(hit.index / pageSize);
      renderItems();
      target = $("items").querySelectorAll(".row")[hit.index % pageSize];
    } else if (hit.kind === "数据") {
      $("d").click();
      renderRows(task.doc, Math.floor(hit.index / 250) * 250);
      target =
        $("rows").querySelectorAll("tr")[
          (hit.index % 250) + (task.doc.Headers?.length ? 1 : 0)
        ];
    } else {
      if (hit.kind === "正文") $("a").click();
      const node = $(hit.kind === "正文" ? "body" : "title");
      const value = node.textContent;
      const mark = el("mark", hit.word);
      node.replaceChildren(
        value.slice(0, hit.at),
        mark,
        value.slice(hit.at + hit.word.length),
      );
      target = mark;
    }
    if (target) {
      target.classList.add("foundHere");
      target.scrollIntoView({ block: "center", inline: "nearest" });
    }
  }
  function draw() {
    const list = $("findResults");
    list.replaceChildren();
    $("findBack").disabled = !page;
    $("findNext").disabled = (page + 1) * step >= hits.length;
    $("findPage").textContent = hits.length
      ? page + 1 + " / " + Math.ceil(hits.length / step)
      : "";
    $("findExport").disabled = !hits.length;
    $("findPager").hidden = hits.length <= step;
    for (const hit of hits.slice(page * step, (page + 1) * step)) {
      const b = btn("", () => locate(hit)),
        line = el("div", "");
      const heading = el("div", "", "bar");
      const label =
        hit.kind + (hit.kind === "标题" ? "" : " · " + (hit.index + 1));
      heading.append(
        el("b", hit.task.doc.Title || hit.task.name, "grow"),
        el("small", label, "pill"),
      );
      if (hit.task.warning) heading.append(el("small", "沿用原结果", "error"));
      line.append(hit.before, el("mark", hit.word), hit.after);
      b.append(heading, line, el("small", hit.task.name));
      list.append(b);
    }
    list.scrollTop = 0;
  }
  function search(delay = 0, keepPage = false) {
    clearTimeout(timer);
    const id = ++generation;
    const query = $("findText").value.trim(),
      kind = $("findKind").value,
      sensitive = $("findExact").checked;
    if (!keepPage || lastQuery !== query) page = 0;
    lastQuery = query;
    hits = [];
    draw();
    const summary = $("findInfo");
    const pages = tasks.filter((t) => t.doc);
    if (!query) {
      summary.textContent =
        "可在 " +
        pages.length +
        " 个已提取页面中查找。每行、每个资源或每条数据只列一次。";
      return;
    }
    summary.textContent = "正在查找…";
    timer = setTimeout(async () => {
      const pattern = findPattern(query, sensitive);
      const results = [],
        matched = new Set();
      let burst = performance.now(),
        n = 0,
        truncated = false;
      scan: for (const task of pages) {
        for (const rec of searchable(task.doc, kind)) {
          if (++n % 128 === 0 && performance.now() - burst > 10) {
            await new Promise((done) => setTimeout(done, 0));
            if (id !== generation) return;
            burst = performance.now();
          }
          const hit = findHit(rec, pattern);
          if (hit) {
            if (results.length === limit) {
              truncated = true;
              break scan;
            }
            matched.add(task);
            results.push({ ...hit, task });
          }
        }
      }
      if (id !== generation) return;
      hits = results;
      page = Math.max(0, Math.min(page, Math.ceil(hits.length / step) - 1));
      summary.textContent = truncated
        ? "仅显示并导出前 10000 项，请缩小查找范围"
        : hits.length
          ? matched.size + " 个页面 · " + hits.length + " 项匹配"
          : "没有匹配结果，请尝试其他关键词";
      draw();
    }, delay);
  }
  $("findOpen").onclick = () => {
    if (busy || pack) return notify("请等待当前任务完成");
    if (!tasks.some((t) => t.doc)) return notify("请先提取网页或打开项目");
    box.showModal();
    $("findText").focus();
    $("findText").select();
    search(0, true);
  };
  $("findText").oninput = (e) => {
    if (!e.isComposing) search(180);
  };
  $("findText").oncompositionend = () => search(100);
  $("findText").onkeydown = (e) => {
    if (e.key === "Enter" && !e.isComposing) {
      if (hits.length) $("findResults").querySelector("button")?.click();
      else search();
    }
  };
  $("findKind").onchange = $("findExact").onchange = () => search();
  $("findBack").onclick = () => {
    if (page) {
      page--;
      draw();
    }
  };
  $("findNext").onclick = () => {
    if ((page + 1) * step < hits.length) {
      page++;
      draw();
    }
  };
  $("findClose").onclick = () => box.close();
  box.onclose = () => {
    if (box.open) return;
    clearTimeout(timer);
    generation++;
    hits = [];
    $("findResults").replaceChildren();
  };
  $("findExport").onclick = () =>
    csv(
      [
        ["页面", "来源", "类别", "序号", "匹配片段", "备注"],
        ...hits.map((h) => [
          h.task.doc.Title,
          h.task.name,
          h.kind,
          h.index + 1,
          snippet(h),
          h.task.warning || "",
        ]),
      ],
      "摘星-搜索结果.csv",
    );
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "f") {
      e.preventDefault();
      if (!box.open) $("findOpen").click();
      else $("findText").focus();
    }
  });
})();
