(() => {
  let queue = [],
    failures = [],
    index = 0,
    revision = 0,
    timer,
    url,
    running = false,
    cancelled = false;
  const panel = $("batchPanel");
  const editor = createMaskEditor(convert, preview);
  $("maskEdit").onclick = async () => {
    if (queue[index] && !running)
      await editor.open(queue[index].file, params());
  };
  function params() {
    const fmt = $("batchType").value.toLowerCase();
    const quality = $("batchQuality").valueAsNumber;
    if (
      fmt !== "png" &&
      (!Number.isInteger(quality) || quality < 5 || quality > 100)
    )
      throw Error("图像质量需为 5 到 100 的整数");
    const rect = $("batchCrop").checked
      ? ["bx", "by", "bw", "bh"].map((id) => $(id).valueAsNumber)
      : null;
    if (
      rect &&
      rect.some(
        (n, i) => !Number.isInteger(n) || n < (i < 2 ? 0 : 1) || n > 32000,
      )
    )
      throw Error("请填写有效的裁剪坐标和宽高");
    return {
      fmt,
      masks: editor.snapshot(),
      anonymous: $("maskAnon").checked,
      quality,
      rect,
      limit: Number($("batchLimit").value),
      note: $("batchNote").value.trim(),
      place: $("batchPlace").value,
    };
  }
  async function convert(file, opts) {
    if (file.size > 64 * 1048576) throw Error("单张超过 64 MiB");
    let img;
    try {
      img = await createImageBitmap(file);
    } catch {
      throw Error("无法解码，请检查图片格式或文件内容");
    }
    const out = document.createElement("canvas");
    try {
      if (
        img.width * img.height > 40000000 ||
        Math.max(img.width, img.height) > 32000
      )
        throw Error("图片超过 4000 万像素或单边超过 32000");
      const { x, y, w, h, W, H } = batchBounds(img, opts);
      out.width = W;
      out.height = H;
      const ctx = out.getContext("2d");
      if (opts.fmt === "jpeg") {
        ctx.fillStyle = "#fff";
        ctx.fillRect(0, 0, W, H);
      }
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(img, x, y, w, h, 0, 0, W, H);
      if (opts.note) {
        const pad = Math.min(W, H) * 0.035;
        ctx.font =
          "600 " +
          Math.max(1, Math.round(Math.min(W, H) * 0.052)) +
          "px Microsoft YaHei, sans-serif";
        ctx.fillStyle = "rgba(255,255,255,.84)";
        ctx.shadowColor = "rgba(0,0,0,.9)";
        ctx.shadowBlur = Math.max(1, pad / 4);
        ctx.shadowOffsetY = 1;
        ctx.textAlign = { r: "right", l: "left", c: "center" }[opts.place[1]];
        ctx.textBaseline = { b: "bottom", t: "top", c: "middle" }[
          opts.place[0]
        ];
        ctx.fillText(
          opts.note,
          { r: W - pad, l: pad, c: W / 2 }[opts.place[1]],
          { b: H - pad, t: pad, c: H / 2 }[opts.place[0]],
          W - pad * 2,
        );
      }
      paintMasks(ctx, opts.masks);
      const blob = await imgBlob(out, "image/" + opts.fmt, opts.quality / 100);
      if (blob.type !== "image/" + opts.fmt)
        throw Error("此浏览器不支持所选格式");
      return { blob, W, H };
    } finally {
      img.close();
      out.width = out.height = 1;
    }
  }
  function release() {
    revision++;
    clearTimeout(timer);
    if (url) URL.revokeObjectURL(url);
    url = null;
    $("batchView").replaceChildren();
  }
  function preview() {
    release();
    const rev = revision,
      item = queue[index];
    $("batchTotal").textContent = queue.length + " 张";
    $("batchNext").disabled = index + 1 >= queue.length;
    $("batchPrev").disabled = !index;
    $("batchGo").disabled = running || !queue.length;
    $("maskEdit").disabled = !item || running;
    $("batchClear").disabled = !queue.length;
    $("batchRect").hidden = !$("batchCrop").checked;
    $("batchQualityBox").hidden = $("batchType").value === "PNG";
    $("batchCaption").textContent = item
      ? index + 1 + " / " + queue.length + " · " + item.file.name
      : "";
    $("batchView").textContent = item ? "准备预览…" : "选图后可预览处理效果";
    if (!item || panel.hidden || running) return;
    timer = setTimeout(async () => {
      try {
        const { blob, W, H } = await convert(item.file, params());
        if (rev !== revision) return;
        const pic = new Image();
        pic.alt = "处理预览";
        pic.src = url = URL.createObjectURL(blob);
        $("batchView").replaceChildren(pic);
        $("batchCaption").textContent +=
          " · " + W + " × " + H + " · " + size(blob.size);
      } catch (e) {
        if (rev === revision) $("batchView").textContent = e.message;
      }
    }, 220);
  }
  function reset() {
    failures = [];
    index = 0;
    $("batchErrors").replaceChildren();
    $("batchInfo").textContent = "";
    $("batchRedo").hidden = true;
    preview();
  }
  $("batchOpen").onclick = () => {
    panel.hidden = false;
    preview();
    panel.scrollIntoView({ block: "nearest" });
  };
  $("batchClose").onclick = () => {
    panel.hidden = true;
    release();
  };
  $("batchNext").onclick = () => {
    if (index + 1 < queue.length) {
      index++;
      preview();
    }
  };
  $("batchPrev").onclick = () => {
    if (index) {
      index--;
      preview();
    }
  };
  $("batchInput").onchange = (e) => {
    const files = [...e.target.files];
    e.target.value = "";
    if (!files.length) return;
    if (queue.length + files.length > 100)
      return notify("每批最多 100 张，请先清空或减少选择");
    for (const file of files) queue.push({ file, id: queue.length + 1 });
    reset();
  };
  $("batchClear").onclick = () => {
    queue = [];
    editor.reset();
    $("maskAnon").checked = false;
    reset();
  };
  $("batchFields").oninput = (e) => {
    if (e.target.type !== "file") preview();
  };
  $("useBounds").onclick = () => {
    if (!current) return notify("请先导入单张图片并填写精确裁剪参数");
    $("batchCrop").checked = true;
    for (const [a, b] of Object.entries({
      bx: "leftPx",
      by: "topPx",
      bw: "cutWidth",
      bh: "cutHeight",
    }))
      $(a).value = $(b).value;
    preview();
  };
  function lock(value) {
    running = value;
    $("batchFields").inert = value;
    for (const id of [
      "batchGo",
      "batchNext",
      "batchPrev",
      "batchClose",
      "batchRedo",
      "batchOpen",
    ])
      $(id).disabled = value;
    $("batchStop").hidden = $("batchMeter").hidden = !value;
  }
  async function process(list) {
    if (running || !list.length) return;
    const opts = params(),
      archive = Object.create(null),
      notes = [],
      bad = [];
    let total = 0,
      done = 0;
    cancelled = false;
    release();
    lock(true);
    $("batchMeter").value = 0;
    $("batchView").textContent = "正在逐张处理…";
    $("batchErrors").replaceChildren();
    try {
      for (const item of list) {
        if (cancelled) break;
        $("batchInfo").textContent =
          "正在处理 " + (notes.length + 1) + " / " + list.length;
        const name = batchFilename(item, opts.fmt, opts.anonymous);
        try {
          const { blob, W, H } = await convert(item.file, opts);
          if (cancelled) break;
          if (total + blob.size > 128 * 1048576)
            throw Error("本包超过 128 MiB，请单独重试或调低尺寸");
          archive[name] = new Uint8Array(await blob.arrayBuffer());
          total += blob.size;
          done++;
          notes.push(name + " · " + W + " × " + H + " · " + size(blob.size));
        } catch (e) {
          const why =
            (opts.anonymous ? name : item.file.name) + " · " + e.message;
          bad.push(item);
          notes.push("失败 · " + why);
          $("batchErrors").append(el("div", why, "error"));
        }
        $("batchMeter").value = notes.length / list.length;
        await sleep(0);
      }
      if (cancelled) {
        $("batchInfo").textContent = "已取消，未生成压缩包";
        return;
      }
      if (done) {
        archive["处理报告.txt"] = fflate.strToU8("\ufeff" + notes.join("\r\n"));
        save(
          new Blob([fflate.zipSync(archive, { level: 0 })], {
            type: "application/zip",
          }),
          "掠影-批量截图-" + Date.now() + ".zip",
        );
      }
      failures = bad;
      $("batchRedo").hidden = !bad.length;
      $("batchInfo").textContent =
        "成功 " +
        done +
        " 张 · 失败 " +
        bad.length +
        " 张" +
        (done ? " · " + size(total) : " · 未生成压缩包");
    } finally {
      lock(false);
      preview();
    }
  }
  $("batchGo").onclick = () => process(queue);
  $("batchRedo").onclick = () => process(failures);
  $("batchStop").onclick = () => {
    cancelled = true;
    $("batchInfo").textContent = "正在停止…";
  };
  preview();
})();
