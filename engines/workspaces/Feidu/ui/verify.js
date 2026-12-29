let verifier = null;
function stopVerify() {
  verifier?.terminate();
  verifier = null;
  $("stopCheck").hidden = $("checkProgress").hidden = true;
  $("localCheck").disabled = false;
}
function clearVerify() {
  stopVerify();
  $("checkSummary").textContent = "";
  $("checkLines").replaceChildren();
  $("missing").onclick = null;
  $("missing").hidden = $("clearCheck").hidden = true;
}
$("stopCheck").onclick = () => {
  clearVerify();
  $("checkSummary").textContent = "已停止核对";
};
$("clearCheck").onclick = clearVerify;
function showVerification(expected, local, hashes) {
  const { matches, remaining, misses } = reconcile(expected, local, hashes);
  const lines = $("checkLines");
  $("checkSummary").textContent =
    "一致 " +
    matches.length +
    " / " +
    expected.length +
    " · 待补 " +
    remaining.length +
    " · 本地未匹配 " +
    misses.length;
  const line = (state, name, style) => {
    const item = el("div", "", "matchLine");
    item.append(el("b", state, style), el("span", name));
    lines.append(item);
  };
  for (const [f, h] of misses) {
    const same = remaining.some((v) => v.Name === f.name);
    line(!h ? "读取失败" : same ? "内容不同" : "未匹配", f.name, "error");
  }
  for (const f of remaining) line("待补", f.Relative || f.Name, "error");
  for (const [a, b] of matches) line("一致", a === b ? a : a + " → " + b, "ok");
  $("clearCheck").hidden = false;
  $("missing").hidden = !remaining.length;
  $("missing").onclick = () => {
    const ids = new Set(sharedFiles.map((f) => f.ID));
    const selected = remaining.filter((f) => ids.has(f.ID));
    if (!selected.length) return notify("待补文件均已撤回，请重新核对");
    checkedFiles = new Set(selected.map((f) => f.ID));
    renderShared();
    notify(
      "已改选 " +
        selected.length +
        " 个待补文件" +
        (selected.length < remaining.length ? "，已跳过撤回项" : ""),
    );
  };
}
$("localCheck").onchange = (e) => {
  const locals = Array.from(e.target.files);
  e.target.value = "";
  if (!locals.length) return;
  const expected = checkedFiles.size
    ? sharedFiles.filter((f) => checkedFiles.has(f.ID))
    : visibleFiles.slice();
  if (!expected.length) return notify("请先选择要核对的共享文件");
  if (expected.length > 1000 || locals.length > 1000)
    return notify("每次最多核对 1000 个文件，请分批选择");
  clearVerify();
  const total = locals.reduce((n, f) => n + f.size, 0);
  const worker = (verifier = new Worker("verify-worker.js"));
  $("stopCheck").hidden = $("checkProgress").hidden = false;
  $("localCheck").disabled = true;
  $("checkProgress").value = 0;
  $("checkSummary").textContent = "正在核对 " + locals.length + " 个本地文件…";
  worker.onerror = () => {
    if (verifier === worker) {
      stopVerify();
      $("checkSummary").textContent =
        "浏览器无法启动核对，请重新加载或换用 Edge";
    }
  };
  worker.onmessage = ({ data }) => {
    if (verifier !== worker) return;
    if (data.result) {
      stopVerify();
      showVerification(expected, locals, data.result);
      return;
    }
    $("checkProgress").value = data.bytes / Math.max(total, 1);
    $("checkSummary").textContent =
      "正在核对 " +
      (data.index + 1) +
      " / " +
      locals.length +
      " · " +
      size(data.bytes) +
      " / " +
      size(total);
  };
  worker.postMessage(locals);
};
