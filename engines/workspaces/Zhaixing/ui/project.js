(() => {
  const status = (message) => {
    $("projectStatus").textContent = message;
  };
  async function locked(operation) {
    if (busy || pack) return notify("请等待提取或打包结束");
    busy = true;
    controls(true);
    $("queue").inert = $("panel").inert = $("urls").disabled = true;
    try {
      await operation();
    } catch (e) {
      status(e.message);
      notify(e.message);
    } finally {
      busy = false;
      controls(false);
      $("queue").inert = $("panel").inert = $("urls").disabled = false;
      renderQueue();
    }
  }
  $("saveProject").onclick = () =>
    locked(async () => {
      if (!tasks.length) throw Error("请先添加网页");
      const config = {
        rule: rule(),
        urls: $("urls").value,
        base: $("base").value,
      };
      const view = {
        tab:
          ["a", "b", "d", "diff"].find((id) =>
            $(id).classList.contains("primary"),
          ) || "a",
        kind: $("kind").value,
        search: $("search").value,
        page: pageIndex,
        diffKind: $("diffKind").value,
        diffOp: $("diffOp").value,
      };
      status("正在整理 " + tasks.length + " 个任务…");
      const output = await ProjectFile.saveProject(
        tasks,
        selected,
        config,
        view,
      );
      save(output, "摘星-" + Date.now() + ".zx.json");
      status(
        "已生成项目文件 · " + tasks.length + " 个任务 · " + size(output.size),
      );
    });
  function choose(id, value) {
    if ([...$(id).options].some((o) => o.value === value)) $(id).value = value;
  }
  $("openShortcut").onclick = () => $("openProject").click();
  $("openProject").onchange = (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    locked(async () => {
      if (file.size > ProjectFile.limit)
        throw Error("项目超过 64 MiB，无法载入");
      const restored = ProjectFile.readProject(
        await file.text(),
        validateRule,
        Changes.parse,
      );
      if (
        (tasks.length ||
          $("urls").value.trim() ||
          $("base").value.trim() ||
          rule().Selector ||
          rule().Fields.length) &&
        !confirm(
          "打开 " +
            restored.tasks.length +
            " 个任务将替换当前列表和规则。尚未保存的内容会丢失，继续打开吗？",
        )
      ) {
        status("已取消，当前任务未变");
        return;
      }
      const { config, view } = restored;
      resetResults();
      restoreRule(config.rule);
      $("urls").value = config.urls;
      $("base").value = config.base;
      tasks = restored.tasks;
      if (restored.selected) {
        select(restored.selected);
        choose("kind", view.kind);
        $("search").value = view.search;
        pageIndex = view.page;
        renderItems();
        choose("diffKind", view.diffKind);
        choose("diffOp", view.diffOp);
        $(view.tab).click();
      }
      status("已恢复 " + tasks.length + " 个任务 · 未重新请求网页");
    });
  };
})();
