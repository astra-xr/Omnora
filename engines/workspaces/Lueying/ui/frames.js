(() => {
  const src = $("video"),
    panel = $("framesPanel"),
    sheet = $("frameSheet"),
    progress = $("framesProgress");
  let job = null,
    overview;
  function status(text, error = false) {
    $("framesState").textContent = text;
    $("framesState").classList.toggle("error", error);
  }
  const plan = () =>
    planFrames(
      $("frameStart").valueAsNumber,
      $("frameEnd").valueAsNumber,
      src.duration,
      $("frameMode").value,
      $("frameValue").valueAsNumber,
    );
  function clearSheet() {
    overview = null;
    sheet.width = sheet.height = 0;
    $("sheetOutput").hidden = true;
  }
  function describe() {
    if (job) return;
    clearSheet();
    try {
      const list = plan();
      status(
        "预计 " +
          list.length +
          " 张 · " +
          frameStamp(list[0]) +
          " 至 " +
          frameStamp(list.at(-1)),
      );
    } catch (e) {
      status(e.message, true);
    }
  }
  src.addEventListener("loadedmetadata", () => {
    $("frameStart").value = 0;
    $("frameEnd").value = Number.isFinite(src.duration)
      ? Math.floor(Math.min(86400, src.duration) * 1000) / 1000
      : "";
    describe();
    if (!$("frameEnd").value)
      status("录像时长未知，请填写终点。截帧将从头顺序读取。");
  });
  for (const input of panel.querySelectorAll("input,select"))
    input.oninput = describe;
  $("frameMode").onchange = () => {
    const count = $("frameMode").value === "count",
      field = $("frameValue");
    field.step = count ? 1 : 0.001;
    field.min = count ? 1 : 0.04;
    field.value = count ? 6 : 1;
    describe();
  };
  $("frameUse").onclick = () => {
    for (const k of ["Start", "End"])
      $("frame" + k).value = $("clip" + k).value;
    describe();
  };
  $("sheetSave").onclick = () => {
    if (overview) save(overview, "掠影-总览-" + Date.now() + ".jpg");
  };
  $("framesStop").onclick = () => job?.abort();
  panel.ontoggle = () => {
    if (job) panel.open = true;
  };
  window.addEventListener("beforeunload", (e) => {
    if (job) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
  function lock(active) {
    for (const node of [
      ...panel.querySelectorAll("button:not(#framesStop),input,select"),
      ...[
        "begin",
        "localVideo",
        "gif",
        "record",
        "clipSave",
        "clipPreview",
      ].map($),
    ])
      node.disabled = active;
    progress.hidden = $("framesStop").hidden = !active;
    progress.value = 0;
  }
  function makeSheet(n, w, h) {
    const cols = Math.min(n, Math.ceil(Math.sqrt(n * 0.7))),
      rows = Math.ceil(n / cols);
    const ratio = Math.min(296 / w, 166 / h),
      width = Math.max(1, Math.round(w * ratio)),
      height = Math.max(1, Math.round(h * ratio));
    sheet.width = cols * 312;
    sheet.height = rows * 206;
    const ctx = sheet.getContext("2d", { alpha: false });
    ctx.fillStyle = "#101925";
    ctx.fillRect(0, 0, sheet.width, sheet.height);
    ctx.font = "bold 15px monospace";
    ctx.textAlign = "center";
    ctx.fillStyle = "#d9e7ff";
    return (frame, i, t) => {
      const x = (i % cols) * 312 + 156,
        y = Math.floor(i / cols) * 206;
      ctx.drawImage(
        frame,
        Math.floor(x - width / 2),
        y + 8 + Math.floor((166 - height) / 2),
        width,
        height,
      );
      ctx.fillText(
        String(i + 1).padStart(3, "0") + "   " + frameStamp(t),
        x,
        y + 194,
      );
    };
  }
  async function position(v, at, signal) {
    if (Number.isFinite(v.duration)) {
      if (Math.abs(v.currentTime - at) > 0.0001) {
        const done = mediaReady(v, "seeked", signal);
        v.currentTime = at;
        await done;
      }
    } else if (v.currentTime < at) {
      // Recordings without an index must be decoded in order. Pause during image encoding.
      const timeout = performance.now() + (at - v.currentTime) * 1000 + 10000;
      await v.play();
      while (v.currentTime + 0.002 < at && !signal.aborted && !v.ended) {
        if (v.error || performance.now() > timeout)
          throw Error("读取超时，请检查视频并保持窗口在前台");
        await sleep(8);
      }
      v.pause();
    }
    signal.throwIfAborted();
    if (v.ended || Math.abs(v.currentTime - at) > 0.08)
      throw Error(
        "无法定位至 " + frameStamp(at) + "，请缩短范围并保持窗口在前台",
      );
  }
  $("framesSave").onclick = async () => {
    if (job || gifJob || $("begin").disabled)
      return status("请先结束录制或其他导出", true);
    if (src.readyState < 2 || !src.videoWidth)
      return status("请先加载可播放的视频", true);
    let times;
    try {
      times = plan();
    } catch (e) {
      return status(e.message, true);
    }
    clearSheet();
    const signal = (job = new AbortController()).signal;
    const v = document.createElement("video"),
      canvas = document.createElement("canvas");
    const ext = $("frameFormat").value,
      mime = ext === "png" ? "image/png" : "image/jpeg";
    const archive = {},
      index = ["序号,目标秒数,文件名,宽度,高度"];
    let total = 0;
    async function add(name, blob) {
      total += blob.size;
      if (total > 96 * 1024 ** 2)
        throw Error("图片总量超过 96 MiB，请减少张数或降低分辨率");
      archive[name] = new Uint8Array(await blob.arrayBuffer());
    }
    lock(true);
    status("正在读取视频…");
    try {
      v.muted = true;
      v.preload = "auto";
      v.playsInline = true;
      signal.addEventListener("abort", () => v.pause(), { once: true });
      const ready = mediaReady(v, "loadeddata", signal);
      v.src = src.src;
      await ready;
      const scale = Math.min(
        1,
        Number($("frameEdge").value) / Math.max(v.videoWidth, v.videoHeight),
      );
      const w = (canvas.width = Math.max(1, Math.round(scale * v.videoWidth))),
        h = (canvas.height = Math.max(1, Math.round(scale * v.videoHeight)));
      const draw = makeSheet(times.length, w, h),
        ctx = canvas.getContext("2d", { alpha: false });
      for (const [i, time] of times.entries()) {
        signal.throwIfAborted();
        status(
          "截帧 " + (i + 1) + " / " + times.length + " · " + frameStamp(time),
        );
        await position(v, time, signal);
        ctx.drawImage(v, 0, 0, w, h);
        draw(canvas, i, time);
        const name =
          String(i + 1).padStart(3, "0") +
          "_" +
          frameStamp(time).replaceAll(":", "-") +
          "." +
          ext;
        await add(name, await imgBlob(canvas, mime, 0.92));
        index.push([i + 1, time.toFixed(3), name, w, h].join(","));
        progress.value = (i + 1) / times.length;
      }
      status("正在生成总览图…");
      overview = await imgBlob(sheet, "image/jpeg", 0.92);
      await add("总览.jpg", overview);
      archive["时间清单.csv"] = fflate.strToU8("\ufeff" + index.join("\r\n"));
      signal.throwIfAborted();
      const zip = new Blob([fflate.zipSync(archive, { level: 0 })], {
        type: "application/zip",
      });
      save(zip, "掠影-截帧-" + Date.now() + ".zip");
      $("sheetOutput").hidden = false;
      status(
        "已导出 " +
          times.length +
          " 张 · " +
          w +
          " × " +
          h +
          " · " +
          size(zip.size),
      );
    } catch (e) {
      clearSheet();
      status(
        signal.aborted ? "已取消，未保存文件" : e.message,
        !signal.aborted,
      );
    } finally {
      v.pause();
      v.removeAttribute("src");
      v.load();
      canvas.width = canvas.height = 0;
      job = null;
      lock(false);
    }
  };
})();
