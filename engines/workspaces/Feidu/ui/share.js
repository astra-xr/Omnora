let sharedFiles = [],
  checkedFiles = new Set(),
  visibleFiles = [],
  previewLink = null,
  previewID = null;
function hidePicture() {
  $("picture").close();
  if (previewLink) URL.revokeObjectURL(previewLink);
  previewLink = previewID = null;
  $("photo").removeAttribute("src");
}
$("dismiss").onclick = hidePicture;
$("picture").oncancel = hidePicture;
async function previewPhoto(f) {
  hidePicture();
  previewID = f.ID;
  $("caption").textContent = f.Name;
  $("resolution").textContent = "正在加载…";
  $("picture").showModal();
  try {
    const blob = await api("preview?id=" + f.ID, {}, "blob");
    if (previewID !== f.ID) return;
    previewLink = URL.createObjectURL(blob);
    $("photo").src = previewLink;
    await $("photo").decode();
    if (previewID === f.ID)
      $("resolution").textContent =
        $("photo").naturalWidth +
        " × " +
        $("photo").naturalHeight +
        " · " +
        size(f.Size);
  } catch (e) {
    if (previewID === f.ID) $("resolution").textContent = e.message;
  }
}
function selectionInfo() {
  const total = sharedFiles
    .filter((f) => checkedFiles.has(f.ID))
    .reduce((s, f) => s + f.Size, 0);
  $("picked").textContent =
    "匹配 " +
    visibleFiles.length +
    " · 已选 " +
    checkedFiles.size +
    " 个 · " +
    size(total);
  $("savePicked").disabled = !checkedFiles.size;
  $("deselect").disabled = !checkedFiles.size;
  $("selectVisible").disabled = !visibleFiles.length;
}
function renderShared() {
  const query = $("filter").value.trim().toLowerCase(),
    side = $("from").value;
  visibleFiles = sharedFiles.filter(
    (f) =>
      (!side || f.From === side) &&
      (f.Relative || f.Name).toLowerCase().includes(query),
  );
  const sort = $("order").value;
  if (sort === "size") visibleFiles.sort((a, b) => b.Size - a.Size);
  if (sort === "name")
    visibleFiles.sort((a, b) =>
      (a.Relative || a.Name).localeCompare(b.Relative || b.Name, "zh-CN", {
        numeric: true,
      }),
    );
  $("count").textContent = sharedFiles.length + " 个文件";
  $("bundle").hidden = $("filters").hidden = !sharedFiles.length;
  $("items").replaceChildren();
  $("folderHint").hidden = !$("treeMode").checked || !sharedFiles.length;
  const view = folderView(visibleFiles, sort);
  visibleFiles = view.all;
  if (!visibleFiles.length)
    $("items").append(
      el(
        "div",
        sharedFiles.length
          ? "没有符合筛选条件的文件"
          : "发送后，文件会出现在这里",
        "empty",
      ),
    );
  const fragment = document.createDocumentFragment();
  for (const f of view.direct) {
    const row = el("div", "", "row"),
      body = el("label", "", "grow"),
      pick = el("input", "");
    pick.type = "checkbox";
    pick.id = "pick-" + f.ID;
    pick.checked = checkedFiles.has(f.ID);
    pick.onchange = () => {
      if (pick.checked) checkedFiles.add(f.ID);
      else checkedFiles.delete(f.ID);
      selectionInfo();
    };
    body.htmlFor = pick.id;
    body.append(
      el("b", $("treeMode").checked ? f.Name : f.Relative || f.Name),
      el("div", f.From + " · " + size(f.Size), "sub"),
    );
    row.append(pick, body);
    const bar = el("div", "", "bar fileOps");
    if (/\.(png|jpe?g|gif)$/i.test(f.Name) && f.Size <= 16777216)
      bar.append(btn("预览", () => previewPhoto(f)));
    bar.append(
      btn("保存", () => download(f.ID)),
      btn("校验值", () => copy(f.Hash)),
    );
    if (!guest || f.From === "设备")
      bar.append(
        btn("撤回", async () => {
          await api("remove?id=" + f.ID);
          await refresh();
        }),
      );
    row.append(bar);
    fragment.append(row);
  }
  $("items").append(fragment);
  selectionInfo();
}
function updateFiles(files) {
  $("verifyBox").hidden = !files.length;
  if (!files.length) clearVerify();
  sharedFiles = files.slice().reverse();
  const ids = new Set(files.map((f) => f.ID));
  if (previewID && !ids.has(previewID)) hidePicture();
  for (const id of checkedFiles) if (!ids.has(id)) checkedFiles.delete(id);
  if (!files.length) {
    $("filter").value = "";
    $("from").value = "";
  }
  renderShared();
}
$("selectVisible").onclick = () => {
  for (const f of visibleFiles) checkedFiles.add(f.ID);
  renderShared();
};
$("deselect").onclick = () => {
  checkedFiles.clear();
  renderShared();
};
$("savePicked").onclick = () => {
  if (checkedFiles.size > 1000)
    return notify("请分批选择，每次最多 1000 个文件");
  if (checkedFiles.size) download("picked", [...checkedFiles].join(","));
};
$("filter").oninput = $("order").onchange = $("from").onchange = renderShared;

let folderPath = "";
function goFolder(path) {
  folderPath = path;
  renderShared();
  $("items").scrollTop = 0;
}
$("treeMode").onchange = () => goFolder("");
function folderView(matches, sort) {
  const nav = $("folderNav"),
    tree = $("treeMode").checked;
  nav.hidden = !tree;
  nav.replaceChildren();
  if (!tree) return { all: matches, direct: matches };
  folderPath = closestFolder(sharedFiles, folderPath);
  const parts = folderPath ? folderPath.split("/") : [];
  for (const [i, label] of ["共享根目录", ...parts].entries()) {
    if (i) nav.append(el("span", "›"));
    const b = btn(label, () => goFolder(parts.slice(0, i).join("/")));
    b.disabled = i === parts.length;
    nav.append(b);
  }
  const view = folderSlice(matches, folderPath);
  if (sort === "size") view.groups.sort((a, b) => b.bytes - a.bytes);
  if (sort === "name")
    view.groups.sort((a, b) =>
      a.name.localeCompare(b.name, "zh-CN", { numeric: true }),
    );
  for (const g of view.groups) {
    const row = el("div", "", "row folderRow");
    const pick = el("input", "");
    pick.type = "checkbox";
    pick.setAttribute("aria-label", "选择目录 " + g.name);
    const selected = g.items.filter((f) => checkedFiles.has(f.ID)).length;
    pick.indeterminate = selected > 0 && selected < g.items.length;
    pick.checked = selected === g.items.length;
    pick.onchange = () => {
      for (const f of g.items)
        pick.checked ? checkedFiles.add(f.ID) : checkedFiles.delete(f.ID);
      renderShared();
    };
    const open = btn(g.name, () => goFolder(g.path));
    open.className = "folderOpen grow";
    open.title = "打开文件夹 " + g.name;
    const pack = btn("保存 ZIP", () => {
      if (g.items.length > 1000)
        return notify("此目录匹配超过 1000 个文件，请进入子目录分批保存");
      download("picked", g.items.map((f) => f.ID).join(","));
    });
    row.append(
      pick,
      open,
      el("small", g.items.length + " 个 · " + size(g.bytes)),
      pack,
    );
    $("items").append(row);
  }
  return view;
}
