(() => {
  const dialog = $("stitch"),
    view = $("stitchPreview"),
    list = $("stitchList");
  let items = [],
    active = 0,
    loading = false,
    revision = 0;
  const status = (s, fail = false) => {
    $("stitchStatus").textContent = s;
    $("stitchStatus").className = fail ? "error" : "sub";
  };
  function drawPlan(ctx, plan) {
    for (const { image, top, x, y, h } of plan.strips)
      ctx.drawImage(image, 0, top, image.width, h, x, y, image.width, h);
  }
  function plan() {
    return stitchLayout(items, $("stitchAlign").value);
  }
  function render() {
    view.hidden = true;
    $("stitchApply").disabled = true;
    $("stitchSize").textContent = "";
    if (loading || !items.length) return;
    try {
      const layout = plan();
      const { width, height, strips } = layout;
      const seam = strips[active].y;
      const focus = $("stitchFocus").checked;
      const span = focus
        ? Math.min(height, Math.max(150, Math.floor(width * 0.48)))
        : height;
      const start = Math.max(
        0,
        Math.min(height - span, seam - Math.floor(span / 2)),
      );
      const factor = Math.min(1, 1120 / width, 6000 / span);
      view.width = Math.max(1, Math.round(width * factor));
      view.height = Math.max(1, Math.round(span * factor));
      const ctx = view.getContext("2d");
      ctx.scale(view.width / width, view.height / span);
      ctx.translate(0, -start);
      drawPlan(ctx, layout);
      if ($("stitchLines").checked) {
        ctx.lineWidth = 2 / factor;
        ctx.setLineDash([7 / factor, 5 / factor]);
        for (const [i, s] of strips.entries())
          if (i) {
            ctx.strokeStyle = i === active ? "#ed4d34" : "#7164f5";
            ctx.beginPath();
            ctx.moveTo(0, s.y);
            ctx.lineTo(width, s.y);
            ctx.stroke();
          }
      }
      view.hidden = false;
      $("stitchApply").disabled = false;
      $("stitchSize").textContent =
        items.length + " 张 · " + width + " × " + height + " px";
      status(
        items[active].auto
          ? active === 0
            ? "首张保留顶部"
            : items[active].top
              ? "已识别重叠 " + items[active].top + " 像素"
              : "未识别可靠重叠，已保留全部顶部"
          : "已使用手动裁剪值",
      );
    } catch (e) {
      status(e.message, true);
    }
  }
  function autoTrim() {
    items.forEach((t, i) => {
      if (!t.auto) return;
      if (!i) {
        t.top = 0;
        return;
      }
      const prev = items[i - 1];
      if (t.prev !== prev.image) {
        t.prev = prev.image;
        t.overlap = detectOverlap(prev.image, t.image);
      }
      t.top = Math.max(0, t.overlap - prev.bottom);
    });
  }
  function refresh() {
    autoTrim();
    list.replaceChildren();
    items.forEach((t, i) => {
      const b = btn("", () => {
        active = i;
        refresh();
      });
      const thumb = document.createElement("canvas");
      thumb.width = 56;
      thumb.height = 44;
      const scale = Math.min(56 / t.image.width, 44 / t.image.height);
      thumb
        .getContext("2d")
        .drawImage(
          t.image,
          0,
          0,
          t.image.width * scale,
          t.image.height * scale,
        );
      const name = el("div", "", "grow");
      name.append(
        el("b", i + 1 + " · " + t.name),
        el("div", t.image.width + " × " + t.image.height + " px", "sub"),
      );
      b.append(thumb, name);
      b.setAttribute("aria-pressed", String(i === active));
      list.append(b);
    });
    const row = items[active];
    $("stitchEditor").hidden = !row;
    $("stitchReset").disabled = !row;
    if (row) {
      for (const [id, v] of [
        ["trimTop", row.top],
        ["trimBottom", row.bottom],
      ]) {
        $(id).max = row.image.height - 1;
        $(id).value = Number.isFinite(v) ? v : "";
      }
      $("stitchUp").disabled = !active;
      $("stitchDown").disabled = active === items.length - 1;
      $("stitchAuto").disabled = !active;
      list.children[active].scrollIntoView({ block: "nearest" });
    } else status("请添加截图");
    render();
  }
  function dispose() {
    revision++;
    loading = false;
    for (const t of items) t.image.close();
    items = [];
    active = 0;
    list.replaceChildren();
    view.width = view.height = 1;
    view.hidden = true;
    $("stitchGrid").inert = false;
  }
  async function append(files) {
    if (loading || !files.length) return;
    if (!dialog.open) {
      dispose();
      dialog.showModal();
      $("stitchFocus").checked = false;
      refresh();
    }
    if (items.length + files.length > 60) {
      status("一次最多 60 张，请分批处理", true);
      return;
    }
    const rev = revision;
    loading = true;
    $("stitchGrid").inert = true;
    $("stitchApply").disabled = true;
    let total = items.reduce((n, t) => n + t.image.width * t.image.height, 0);
    const next = [];
    try {
      for (const f of files) {
        status("正在读取 " + (next.length + 1) + " / " + files.length);
        let image;
        try {
          image = await createImageBitmap(f);
        } catch {
          throw Error(f.name + " 无法解码，请换用有效图片");
        }
        if (rev !== revision) {
          image.close();
          return;
        }
        next.push({ name: f.name, image, top: 0, bottom: 0, auto: true });
        total += image.width * image.height;
        if (total > 65000000 || image.width > 32000 || image.height > 32000)
          throw Error("源图合计最多 6500 万像素，单边最多 32000 像素");
      }
      items.push(...next);
      next.length = 0;
      active = items.length - 1;
      loading = false;
      refresh();
    } catch (e) {
      if (rev === revision) {
        loading = false;
        refresh();
        status(e.message, true);
      }
    } finally {
      next.forEach((t) => t.image.close());
      if (rev === revision) {
        loading = false;
        $("stitchGrid").inert = false;
      }
    }
  }
  for (const id of ["stack", "stitchAdd"])
    $(id).onchange = (e) => {
      const files = [...e.target.files];
      e.target.value = "";
      append(files);
    };
  for (const event of ["paste", "drop"])
    dialog.addEventListener(event, (e) => {
      e.stopPropagation();
      e.preventDefault();
      append(
        [...(e.clipboardData || e.dataTransfer).files].filter((f) =>
          f.type.startsWith("image/"),
        ),
      );
    });
  dialog.onkeydown = (e) => {
    e.stopPropagation();
    if (e.ctrlKey && e.key === "s") e.preventDefault();
  };
  dialog.onclose = () => {
    if (!dialog.open) dispose();
  };
  $("stitchCancel").onclick = () => dialog.close();
  function move(dir) {
    const to = active + dir;
    if (to < 0 || to >= items.length) return;
    const t = items[active];
    items[active] = items[to];
    items[to] = t;
    active = to;
    refresh();
  }
  $("stitchUp").onclick = () => move(-1);
  $("stitchDown").onclick = () => move(1);
  $("stitchRemove").onclick = () => {
    items.splice(active, 1)[0].image.close();
    active = Math.max(0, Math.min(active, items.length - 1));
    refresh();
  };
  $("stitchReset").onclick = () => {
    items.forEach((t) => {
      t.auto = true;
      t.bottom = 0;
    });
    refresh();
  };
  $("stitchAuto").onclick = () => {
    items[active].auto = true;
    refresh();
  };
  $("trimTop").oninput = () => {
    items[active].auto = false;
    items[active].top = $("trimTop").valueAsNumber;
    render();
  };
  $("trimBottom").oninput = () => {
    items[active].bottom = $("trimBottom").valueAsNumber;
    autoTrim();
    render();
  };
  for (const id of ["stitchAlign", "stitchLines", "stitchFocus"])
    $(id).onchange = render;
  $("stitchApply").onclick = () => {
    if (loading) return;
    try {
      const layout = plan();
      const out = document.createElement("canvas");
      out.width = layout.width;
      out.height = layout.height;
      const ctx = out.getContext("2d", { willReadFrequently: true });
      drawPlan(ctx, layout);
      const img = ctx.getImageData(0, 0, out.width, out.height);
      out.width = out.height = 1;
      number = 1;
      remember(img);
      resetBounds();
      positionView(null);
      dialog.close();
      c.scrollIntoView({ block: "nearest" });
    } catch (e) {
      status("拼接失败，已保留原画布。" + e.message, true);
    }
  };
})();
