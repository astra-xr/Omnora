// Projects contain data only. Never restore event handlers or schedule network work.
const ProjectFile = (() => {
  const limit = 64 * 1024 * 1024,
    format = "ZhaixingProject/1";
  const str = (x) => typeof x === "string";
  const valid = (v, message) => {
    if (!v) throw Error(message || "项目内容不完整或格式有误");
  };
  function indexes(items, set) {
    const ids = new Map(items.map((v, i) => [v, i]));
    return [...set].map((v) => ids.get(v)).filter(Number.isInteger);
  }
  function unpackIds(items, ids) {
    valid(
      Array.isArray(ids) &&
        ids.length <= items.length &&
        new Set(ids).size === ids.length &&
        ids.every((i) => Number.isInteger(i) && i >= 0 && i < items.length),
      "项目中的资源选择已损坏",
    );
    return ids.map((i) => items[i]);
  }
  async function encodeFile(file) {
    if (!file) return null;
    const bytes = new Uint8Array(await file.arrayBuffer());
    const blocks = [];
    for (let i = 0; i < bytes.length; i += 24576)
      blocks.push(btoa(String.fromCharCode(...bytes.subarray(i, i + 24576))));
    return blocks.join("");
  }
  function decodeFile(data, name) {
    if (data === null) return null;
    valid(
      str(data) && data.length <= 16 * 1024 * 1024 && data.length % 4 === 0,
      "本地页面过大或内容不完整",
    );
    try {
      const raw = atob(data);
      valid(raw.length <= 12 * 1024 * 1024);
      const bytes = new Uint8Array(raw.length);
      for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
      return new File([bytes], name, { type: "text/html" });
    } catch {
      throw Error("本地页面内容已损坏");
    }
  }
  function cleanDoc(d) {
    if (d === null) return null;
    valid(
      d &&
        [d.Title, d.URL, d.Text, d.Markdown].every(str) &&
        Array.isArray(d.Items) &&
        d.Items.length <= 3000,
    );
    valid(
      d.Headers === null ||
        (Array.isArray(d.Headers) &&
          d.Headers.length <= 16 &&
          d.Headers.every(str)),
    );
    valid(
      Array.isArray(d.Rows) &&
        d.Rows.length <= 5000 &&
        d.Rows.every((r) => Array.isArray(r) && r.every(str)),
    );
    const Items = d.Items.map((i) => {
      valid(
        i && [i.URL, i.Kind, i.Name].every(str) && /^https?:\/\//i.test(i.URL),
        "资源地址或字段无效",
      );
      return { URL: i.URL, Kind: i.Kind, Name: i.Name };
    });
    return {
      Title: d.Title,
      URL: d.URL,
      Text: d.Text,
      Markdown: d.Markdown,
      Items,
      Headers: d.Headers,
      Rows: d.Rows,
    };
  }
  async function saveProject(tasks, selected, config, view) {
    const head = {
      format,
      config,
      view,
      selected: tasks.indexOf(selected),
      saved: new Date().toISOString(),
    };
    // Assemble one page at a time so an oversized export stops before the next file.
    const parts = [JSON.stringify(head).slice(0, -1) + ',"pages":['];
    let total = new Blob(parts).size + 2;
    for (const t of tasks) {
      const {
        name,
        url,
        doc = null,
        state,
        readAt = "",
        warning = "",
        report = "",
        baseline = null,
        previous = null,
        compareKey = "-1",
      } = t;
      const resources = doc?.Items || [];
      const page = {
        name,
        url,
        doc,
        state,
        readAt,
        warning,
        report,
        baseline,
        previous,
        compareKey,
        picked: indexes(resources, t.picked),
        failed: indexes(resources, t.failed || []),
        file: await encodeFile(t.file),
      };
      const blob = new Blob([
        parts.length > 1 ? "," : "",
        JSON.stringify(page),
      ]);
      total += blob.size;
      if (total > limit)
        throw Error("项目超过 64 MiB，请保留当前任务并改用单页快照或导出结果");
      parts.push(blob);
    }
    return new Blob([...parts, "]}"], { type: "application/json" });
  }
  function readProject(text, validateRule, parseSnapshot) {
    let root;
    try {
      root = JSON.parse(text);
    } catch {
      throw Error("项目文件无法解析，可能已损坏");
    }
    valid(
      root?.format === format,
      "请选择摘星保存的项目文件，单页快照请在「变化」中载入",
    );
    valid(
      Array.isArray(root.pages) &&
        root.pages.length > 0 &&
        root.pages.length <= 30,
    );
    const { config, view, selected } = root;
    valid(config && str(config.base) && str(config.urls));
    validateRule(config.rule);
    valid(
      view &&
        ["a", "b", "d", "diff"].includes(view.tab) &&
        [view.kind, view.search, view.diffKind, view.diffOp].every(str) &&
        Number.isSafeInteger(view.page) &&
        view.page >= 0 &&
        view.page <= 37,
    );
    const snapshot = (x) =>
      x === null ? null : parseSnapshot(JSON.stringify(x));
    const tasks = root.pages.map((p) => {
      valid(
        p &&
          [
            p.name,
            p.url,
            p.state,
            p.readAt,
            p.warning,
            p.report,
            p.compareKey,
          ].every(str),
      );
      const doc = cleanDoc(p.doc);
      const file = decodeFile(p.file, p.name);
      const resources = doc?.Items || [];
      return {
        name: p.name,
        url: p.url,
        state: p.state,
        readAt: p.readAt,
        warning: p.warning,
        report: p.report,
        compareKey: p.compareKey,
        doc,
        file,
        error: !doc,
        baseline: snapshot(p.baseline),
        previous: snapshot(p.previous),
        picked: new Set(unpackIds(resources, p.picked)),
        failed: unpackIds(resources, p.failed),
      };
    });
    valid(
      Number.isInteger(selected) &&
        (selected === -1
          ? !tasks.some((t) => t.doc)
          : selected >= 0 && selected < tasks.length && tasks[selected].doc),
    );
    return { config, view, tasks, selected: tasks[selected] || null };
  }
  return { limit, saveProject, readProject };
})();
if (typeof module !== "undefined") module.exports = ProjectFile;
