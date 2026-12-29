const c = $("canvas"),
  g = c.getContext("2d", { willReadFrequently: true }),
  imgBlob = (canvas = c, type = "image/png", quality = 0.94) =>
    new Promise((resolve, reject) =>
      canvas.toBlob(
        (b) => (b ? resolve(b) : reject(Error("导出失败，请降低分辨率"))),
        type,
        quality,
      ),
    ),
  sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let past = [],
  future = [],
  current,
  mode = "箭头",
  start,
  number = 1;
function check() {
  if (!current) throw Error("请先截图或导入图片");
}
function show(img) {
  const changed =
    !current || current.width !== img.width || current.height !== img.height;
  start = null;
  if (numbers.has(img)) number = numbers.get(img);
  else numbers.set(img, number);
  c.width = img.width;
  c.height = img.height;
  g.putImageData(img, 0, 0);
  current = img;
  c.hidden = false;
  $("guide").hidden = true;
  $("dims").innerText = c.width + " × " + c.height + " px";
  $("undo").disabled = !past.length;
  $("redo").disabled = !future.length;
  $("viewTools").hidden = $("bounds").hidden = false;
  if (changed) {
    resetBounds();
    positionView(null);
  }
  exportInfo();
}
function remember(nextImage) {
  if (current) past.push(current);
  while (
    past.length > 24 ||
    (past.length > 1 && past.reduce((n, x) => n + x.data.length, 0) > 160e6)
  )
    past.shift();
  future = [];
  show(nextImage || g.getImageData(0, 0, c.width, c.height));
}
function fit(w, h) {
  if (w * h > 40000000 || w > 32000 || h > 32000 || !w || !h)
    throw Error("画布过大或无效，请缩小后重试");
  c.width = w;
  c.height = h;
}
function draw(img) {
  fit(img.videoWidth || img.width, img.videoHeight || img.height);
  g.drawImage(img, 0, 0);
  number = 1;
  remember();
  resetBounds();
  positionView(null);
}
async function load(file) {
  const img = await createImageBitmap(file);
  draw(img);
  img.close();
}
$("file").onchange = (e) => {
  if (e.target.files.length) load(e.target.files[0]);
  e.target.value = "";
};
document.onpaste = (e) => {
  let f = e.clipboardData.files[0];
  if (f && f.type.startsWith("image/")) load(f);
};
document.ondragover = (e) => e.preventDefault();
document.ondrop = (e) => {
  e.preventDefault();
  if (e.dataTransfer.files.length) load(e.dataTransfer.files[0]);
};
// Downsample horizontally without changing row positions. Require identifiable
// detail and agreement across the overlap before cropping any candidate.
function signature(img) {
  let s = document.createElement("canvas");
  s.width = 80;
  s.height = img.height;
  let ctx = s.getContext("2d");
  ctx.drawImage(img, 0, 0, s.width, s.height);
  let pixels = ctx.getImageData(0, 0, s.width, s.height).data;
  let rows = new Uint8Array(80 * img.height);
  for (let i = 0; i < rows.length; i++)
    rows[i] =
      (pixels[i * 4] * 3 + pixels[i * 4 + 1] * 6 + pixels[i * 4 + 2]) / 10;
  return rows;
}
function detectOverlap(top, bottom) {
  if (top.width !== bottom.width) return 0;
  let a = signature(top),
    b = signature(bottom),
    best = 0;
  for (let n = Math.min(top.height, bottom.height) - 1; n >= 20; n--) {
    let detail = 0,
      bad = 0;
    for (let k = 0; k < 25; k++) {
      let off = Math.floor((k * (n - 1)) / 24) * 80,
        pos = (top.height - n) * 80 + off,
        error = 0,
        min = 255,
        max = 0;
      for (let x = 3; x < 77; x++) {
        let v = b[off + x];
        error += Math.abs(a[pos + x] - v);
        min = Math.min(min, v);
        max = Math.max(max, v);
      }
      if (max - min > 28) detail++;
      if (error > 74 * 4 && ++bad > 1) break;
    }
    if (bad <= 1 && detail >= 5) {
      if (best && best - n > 3) return 0;
      if (!best) best = n;
    }
  }
  return best;
}
$("undo").onclick = () => {
  if (past.length) {
    future.push(current);
    show(past.pop());
  }
};
$("redo").onclick = () => {
  if (future.length) {
    past.push(current);
    show(future.pop());
  }
};
$("rotate").onclick = async () => {
  check();
  let i = await createImageBitmap(c);
  fit(i.height, i.width);
  g.translate(c.width, 0);
  g.rotate(Math.PI / 2);
  g.drawImage(i, 0, 0);
  i.close();
  remember();
};
document.onkeydown = (e) => {
  if (e.ctrlKey && !["INPUT", "TEXTAREA"].includes(e.target.tagName)) {
    if (e.key === "z") $("undo").click();
    if (e.key === "y") $("redo").click();
    if (e.key === "s") {
      e.preventDefault();
      $("export").click();
    }
  }
};
for (let color of ["#ff483c", "#ffc137", "#18ad82", "#387df5", "#151521"]) {
  let b = btn("", () => ($("color").value = color));
  b.style.background = color;
  b.title = color;
  $("colors").append(b);
}
$("width").oninput = () => ($("weight").innerText = $("width").value);
for (let tool of [
  "移动",
  "取色",
  "箭头",
  "矩形",
  "圆形",
  "画笔",
  "文字",
  "序号",
  "马赛克",
  "遮盖",
  "裁剪",
]) {
  let b = btn(tool, () => {
    cancelMark();
    stage.classList.toggle("panMode", tool === "移动");
    mode = tool;
    for (let n of $("tools").children) n.classList.toggle("primary", n === b);
    $("text").hidden = tool !== "文字";
    $("tip").innerText =
      {
        文字: "支持多行文字。调整粗细可改变字号。",
        移动: "拖动画面。使用其他工具时，也可以按住空格或鼠标中键拖动。",
        取色: "点击像素设置标注颜色并复制 HEX 值。",
        箭头: "按住 Shift 可将箭头角度对齐到 45° 的倍数。",
        圆形: "按住 Shift 绘制正圆。",
        矩形: "按住 Shift 绘制正方形。",
        序号: "点击画布依次编号。",
        裁剪: "拖出保留范围，松手完成裁剪。",
        遮盖: "拖动绘制实心矩形，适合遮住敏感信息。",
        马赛克: "模糊选区。敏感信息请使用遮盖。",
      }[mode] || "在画布上拖动绘制" + mode + "。";
  });
  $("tools").append(b);
  if (tool === mode) b.click();
}
function point(e) {
  let r = c.getBoundingClientRect();
  return [
    Math.max(
      0,
      Math.min(c.width, Math.round(((e.clientX - r.x) * c.width) / r.width)),
    ),
    Math.max(
      0,
      Math.min(c.height, Math.round(((e.clientY - r.y) * c.height) / r.height)),
    ),
  ];
}
function mark(e, end) {
  let [x, y] = point(e),
    [a, b] = start;
  if (e.shiftKey && ["矩形", "圆形", "裁剪", "遮盖"].includes(mode)) {
    const length = Math.min(
      Math.max(Math.abs(x - a), Math.abs(y - b)),
      x < a ? a : c.width - a,
      y < b ? b : c.height - b,
    );
    x = a + (x < a ? -length : length);
    y = b + (y < b ? -length : length);
  }
  if (e.shiftKey && mode === "箭头") {
    const dir =
      (Math.round(Math.atan2(y - b, x - a) / (Math.PI / 4)) * Math.PI) / 4;
    const dx = Math.cos(dir),
      dy = Math.sin(dir);
    const distance = Math.min(
      Math.hypot(x - a, y - b),
      Math.abs(dx) < 1e-8 ? Infinity : (dx > 0 ? c.width - a : -a) / dx,
      Math.abs(dy) < 1e-8 ? Infinity : (dy > 0 ? c.height - b : -b) / dy,
    );
    x = Math.round(a + dx * distance);
    y = Math.round(b + dy * distance);
  }
  const X = Math.min(a, x),
    Y = Math.min(b, y),
    w = Math.abs(x - a),
    h = Math.abs(y - b),
    z = +$("width").value;
  if (["矩形", "圆形", "裁剪", "遮盖", "马赛克"].includes(mode))
    $("cursorInfo").textContent =
      "X " + X + "   Y " + Y + " · " + w + " × " + h + " px";
  if (mode !== "画笔") g.putImageData(current, 0, 0);
  g.save();
  g.strokeStyle = g.fillStyle = $("color").value;
  g.lineWidth = z;
  g.lineCap = g.lineJoin = "round";
  g.beginPath();
  switch (mode) {
    case "画笔":
      g.moveTo(a, b);
      g.lineTo(x, y);
      g.stroke();
      start = [x, y];
      break;
    case "矩形":
      g.strokeRect(X, Y, w, h);
      break;
    case "遮盖":
      g.fillRect(X, Y, w, h);
      break;
    case "裁剪":
      if (end && w && h) {
        let cut = g.getImageData(X, Y, w, h);
        fit(w, h);
        g.putImageData(cut, 0, 0);
      } else {
        g.setLineDash([8, 5]);
        g.strokeRect(X, Y, w, h);
      }
      break;
    case "圆形":
      g.ellipse(X + w / 2, Y + h / 2, w / 2, h / 2, 0, 0, 2 * Math.PI);
      g.stroke();
      break;
    case "箭头": {
      g.moveTo(a, b);
      g.lineTo(x, y);
      let theta = Math.atan2(y - b, x - a);
      for (let d of [-0.48, 0.48]) {
        g.moveTo(x, y);
        g.lineTo(
          x - (10 + z * 3) * Math.cos(theta + d),
          y - (10 + z * 3) * Math.sin(theta + d),
        );
      }
      g.stroke();
      break;
    }
    case "文字":
      g.font = "bold " + (16 + z * 3) + "px sans-serif";
      g.textBaseline = "top";
      $("text")
        .value.split("\n")
        .forEach((line, i) =>
          g.fillText(line, x, y + i * Math.round((16 + z * 3) * 1.25)),
        );
      break;
    case "序号":
      g.arc(x, y, 13 + z, 0, 2 * Math.PI);
      g.fill();
      g.fillStyle = "white";
      g.font = "bold " + (14 + z) + "px sans-serif";
      g.textAlign = "center";
      g.textBaseline = "middle";
      g.fillText(number, x, y);
      if (end) number++;
      break;
    case "马赛克":
      if (w && h) {
        let temp = document.createElement("canvas");
        temp.width = Math.ceil(w / (6 + z));
        temp.height = Math.ceil(h / (6 + z));
        temp
          .getContext("2d")
          .drawImage(c, X, Y, w, h, 0, 0, temp.width, temp.height);
        g.imageSmoothingEnabled = false;
        g.drawImage(temp, X, Y, w, h);
      }
      break;
  }
  g.restore();
}
let pointer = null;
c.onpointerdown = (e) => {
  if (!e.isPrimary || start || drag || e.button === 2 || startViewGesture(e))
    return;
  if (mode === "文字" && !$("text").value.trim()) {
    notify("请先填写标注文字");
    $("text").focus();
    return;
  }
  c.setPointerCapture(e.pointerId);
  pointer = e.pointerId;
  start = point(e);
  mark(e, false);
};
c.onpointermove = (e) => {
  if (!e.isPrimary || moveView(e)) return;
  inspect(e);
  if (start && pointer === e.pointerId) mark(e, false);
};
c.onpointerup = (e) => {
  if (!e.isPrimary) return;
  if (drag) {
    cancelMark();
    return;
  }
  if (!start || pointer !== e.pointerId) return;
  const [x, y] = point(e);
  if (
    ["矩形", "圆形", "裁剪", "遮盖", "马赛克"].includes(mode) &&
    (x === start[0] || y === start[1]) &&
    (!e.shiftKey || mode === "马赛克" || (x === start[0] && y === start[1]))
  ) {
    cancelMark();
    return;
  }
  mark(e, true);
  start = null;
  remember();
};
c.onpointercancel = cancelMark;
c.onlostpointercapture = () => {
  if (start || drag) cancelMark();
};
function outputSize() {
  const percent = Number($("scale").value);
  return [
    Math.max(1, Math.round((c.width * percent) / 100)),
    Math.max(1, Math.round((c.height * percent) / 100)),
  ];
}
function exportInfo() {
  $("lossy").hidden = $("format").value === "PNG";
  $("qualityLabel").innerText = $("imageQuality").value + "%";
  $("outputSize").innerText = current
    ? "导出 " +
      outputSize().join(" × ") +
      " px" +
      ($("format").value === "JPEG" ? " · 白色底图" : "")
    : "";
}
for (const id of ["imageQuality", "scale", "format"])
  $(id).oninput = exportInfo;
exportInfo();
$("export").onclick = async () => {
  check();
  const fmt = $("format").value.toLowerCase(),
    [width, height] = outputSize();
  const out = document.createElement("canvas");
  out.width = width;
  out.height = height;
  const ctx = out.getContext("2d");
  if (fmt === "jpeg") {
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, width, height);
  }
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(c, 0, 0, width, height);
  const blob = await imgBlob(
    out,
    "image/" + fmt,
    Number($("imageQuality").value) / 100,
  );
  if (blob.type !== "image/" + fmt)
    throw Error("浏览器不支持选择的格式，请改用 PNG");
  save(blob, "掠影-" + Date.now() + "." + fmt);
  notify(width + " × " + height + " px · " + size(blob.size));
};
$("copy").onclick = async () => {
  check();
  await navigator.clipboard.write([
    new ClipboardItem({ "image/png": imgBlob() }),
  ]);
  notify("已复制图片");
};
$("pin").onclick = async () => {
  check();
  if (!window.documentPictureInPicture) throw Error("当前浏览器不支持置顶贴图");
  let pip = await documentPictureInPicture.requestWindow({
    width: 440,
    height: Math.max(130, Math.round((440 * c.height) / c.width)),
  });
  let i = new Image();
  i.src = c.toDataURL();
  i.style = "width:100%;height:100vh;object-fit:contain";
  pip.document.body.style = "background:#15151a;margin:0";
  pip.document.body.append(i);
};
$("ocr").onclick = async () => {
  check();
  $("ocr").disabled = true;
  try {
    let result = await api("ocr", await imgBlob());
    $("result").hidden = false;
    $("recognized").value = result || "未识别到文字";
  } finally {
    $("ocr").disabled = false;
  }
};
$("copytext").onclick = () => copy($("recognized").value);
async function poll() {
  try {
    let r = await fetch("/api/snap", {
      method: "POST",
      headers: { "X-Session": key },
    });
    if (r.status === 205) {
      $("hot").innerText = "快捷键不可用，请使用截取画面";
      return;
    }
    if (r.status === 200) {
      await load(await r.blob());
      notify("已截取桌面");
    }
    $("hot").innerText = "全局截图  Ctrl + Alt + S";
  } catch {
    return;
  }
  setTimeout(poll, 750);
}
poll();
async function capture(video, audio) {
  if (!navigator.mediaDevices?.getDisplayMedia)
    throw Error("请使用桌面版 Edge 或 Chrome");
  return navigator.mediaDevices.getDisplayMedia({ video, audio });
}
const release = (s) => s?.getTracks().forEach((t) => t.stop());
$("shot").onclick = async () => {
  let stream = await capture(true, false);
  try {
    let v = document.createElement("video");
    v.muted = true;
    v.srcObject = stream;
    await v.play();
    for (let i = +$("delay").value; i; i--) {
      notify(i + " 秒后截图");
      await sleep(1000);
    }
    if (!stream.active) throw Error("屏幕共享已结束");
    draw(v);
    notify("已截取画面");
  } finally {
    release(stream);
  }
};
$("record").onclick = () => ($("studio").hidden = !$("studio").hidden);
let rec,
  screenStream,
  micStream,
  audioCtx,
  recBlob,
  timer,
  streaming = false,
  finalizing = false,
  unsaved = false;
function settings(on) {
  for (const k of [
    "begin",
    "record",
    "disk",
    "limit",
    "fps",
    "quality",
    "mic",
    "system",
    "localVideo",
  ])
    $(k).disabled = !on;
}
function cleanup() {
  release(screenStream);
  release(micStream);
  audioCtx?.close();
  audioCtx = null;
  clearInterval(timer);
  $("pause").hidden = $("finish").hidden = true;
}
function stop() {
  if (rec && rec.state !== "inactive") {
    $("pause").disabled = $("finish").disabled = true;
    rec.stop();
  }
}
function showVideo(src, blob) {
  gifJob?.abort();
  const v = $("video");
  v.pause();
  if (v.src.startsWith("blob:")) URL.revokeObjectURL(v.src);
  recBlob = blob;
  v.src = src;
  $("play").hidden = false;
  $("download").hidden = !blob;
}
$("openFolder").onclick = () => api("record/open");
$("localVideo").onchange = (e) => {
  let file = e.target.files[0];
  e.target.value = "";
  if (!file || (unsaved && !confirm("当前录像尚未导出，仍要替换预览吗？")))
    return;
  showVideo(URL.createObjectURL(file), null);
  unsaved = false;
};
window.addEventListener("beforeunload", (e) => {
  if (
    finalizing ||
    rec?.state === "recording" ||
    rec?.state === "paused" ||
    unsaved
  ) {
    e.preventDefault();
    e.returnValue = true;
  }
});
$("quit").onclick = async () => {
  if (finalizing || (rec && rec.state !== "inactive"))
    return notify("请先结束录制，等待保存完成");
  if (
    !confirm(unsaved ? "上次录像尚未导出，确定放弃并退出？" : "确定退出掠影？")
  )
    return;
  await api("exit");
  unsaved = false;
  document.body.innerText = "服务已停止，可以关闭窗口。";
  window.close();
};
$("begin").onclick = async () => {
  if (unsaved && !confirm("上一段录像尚未导出，继续录制会替换它。确定继续？"))
    return;
  const limit = $("limit").valueAsNumber;
  if (!Number.isInteger(limit) || limit < 0 || limit > 86400) {
    $("limit").focus();
    return notify("录制时长需为 0 到 86400 之间的整数秒");
  }
  let session = null;
  streaming = $("disk").checked;
  settings(false);
  try {
    $("video").pause();
    let rate = parseInt($("fps").value);
    screenStream = await capture(
      { frameRate: { ideal: rate, max: rate } },
      $("system").checked,
    );
    let out = new MediaStream(screenStream.getVideoTracks());
    micStream = $("mic").checked
      ? await navigator.mediaDevices.getUserMedia({ audio: true })
      : null;
    let sources = [screenStream, micStream].filter(
      (s) => s?.getAudioTracks().length,
    );
    if ($("system").checked && !screenStream.getAudioTracks().length)
      notify("没有共享系统音频，本次不包含系统声音");
    if (sources.length) {
      audioCtx = new AudioContext();
      await audioCtx.resume();
      const dst = audioCtx.createMediaStreamDestination();
      for (const s of sources) audioCtx.createMediaStreamSource(s).connect(dst);
      out.addTrack(dst.stream.getAudioTracks()[0]);
    }
    const mimeType = [
      "video/webm;codecs=vp9,opus",
      "video/webm;codecs=vp8,opus",
      "video/webm",
    ].find((x) => MediaRecorder.isTypeSupported(x));
    if (!mimeType) throw Error("当前浏览器不支持 WebM 录制");
    rec = new MediaRecorder(out, {
      mimeType,
      videoBitsPerSecond: +$("quality").value * 1e6,
    });
    if (streaming) session = await api("record/start");
    let chunks = [],
      bytes = 0,
      written = 0,
      chain = Promise.resolve(),
      failure = "",
      started = performance.now(),
      pausedAt = 0,
      pausedTime = 0;
    let timed = false;
    const update = () => {
      const seconds = Math.max(
        0,
        Math.floor(
          ((pausedAt || performance.now()) - started - pausedTime) / 1000,
        ),
      );
      if (
        limit > 0 &&
        seconds >= limit &&
        rec.state === "recording" &&
        !timed
      ) {
        timed = true;
        stop();
        notify("已到设定时长，正在完成录制");
        return;
      }
      $("clock").innerText =
        Math.floor(seconds / 60) +
        ":" +
        String(seconds % 60).padStart(2, "0") +
        " · " +
        size(bytes) +
        (limit ? " · 剩余 " + Math.max(0, limit - seconds) + " 秒" : "");
    };
    rec.onpause = () => {
      pausedAt = performance.now();
    };
    rec.onresume = () => {
      if (pausedAt) pausedTime += performance.now() - pausedAt;
      pausedAt = 0;
    };
    async function append(chunk) {
      if (failure) return;
      for (let start = 0; start < chunk.size; start += 4194304) {
        const data = chunk.slice(start, start + 4194304);
        const route = "record/write?id=" + session.id + "&offset=" + written;
        try {
          written = await api(route, data);
        } catch (e) {
          if (!(e instanceof TypeError)) throw e;
          written = await api(route, data);
        }
      }
    }
    rec.ondataavailable = (e) => {
      if (!e.data.size) return;
      bytes += e.data.size;
      if (streaming) {
        chain = chain
          .then(() => append(e.data))
          .catch((e) => {
            failure = e.message;
            stop();
          });
        if (bytes - written > 64 * 1024 * 1024) {
          notify("磁盘写入速度不足，正在结束录制");
          stop();
        }
      } else {
        chunks.push(e.data);
        if (bytes > 450e6) {
          notify("达到 450 MB，已停止录制");
          stop();
        }
      }
    };
    rec.onerror = () => {
      failure = "编码器异常";
      stop();
    };
    rec.onstop = async () => {
      finalizing = true;
      cleanup();
      $("clock").innerText = "正在完成保存…";
      try {
        await chain;
        if (session) {
          const path = await api("record/finish", {
            id: session.id,
            size: bytes,
            incomplete: !!failure,
          });
          showVideo("/api/record/play?id=" + session.id, null);
          unsaved = false;
          $("trackStatus").innerText = "已保存至 " + path;
        } else if (bytes) {
          const blob = new Blob(chunks, { type: rec.mimeType });
          chunks = [];
          showVideo(URL.createObjectURL(blob), blob);
          unsaved = true;
          $("trackStatus").innerText = failure
            ? "录像可能不完整，请检查后导出"
            : "录像尚未保存，请点击保存录像。";
        } else throw Error("未收到有效画面");
        $("clock").innerText = size(bytes);
      } catch (e) {
        $("trackStatus").innerText = [failure, e.message]
          .filter(Boolean)
          .join(" · ");
        $("clock").innerText = "未完整保存";
      } finally {
        finalizing = false;
        settings(true);
      }
    };
    screenStream.getVideoTracks()[0].onended = stop;
    if (!screenStream.active) throw Error("共享已结束");
    rec.start(750);
    $("trackStatus").innerText = streaming
      ? "正在写入 " + session.path + ".part"
      : "内存录制中，请结束后手动保存";
    $("pause").innerText = "暂停";
    $("pause").hidden =
      $("finish").hidden =
      $("pause").disabled =
      $("finish").disabled =
        false;
    started = performance.now();
    update();
    timer = setInterval(update, 200);
  } catch (e) {
    cleanup();
    settings(true);
    if (session)
      api("record/finish", { id: session.id, size: 0, incomplete: true }).catch(
        () => {},
      );
    throw e;
  }
};
$("pause").onclick = () => {
  if (rec.state === "paused") {
    rec.resume();
    $("pause").innerText = "暂停";
  } else if (rec.state === "recording") {
    rec.pause();
    $("pause").innerText = "继续";
  }
};
$("finish").onclick = stop;
$("download").onclick = () => {
  if (!recBlob) return;
  save(recBlob, "掠影-" + Date.now() + ".webm");
  unsaved = false;
  $("trackStatus").innerText = "已提交下载，请在下载列表确认保存结果。";
};
$("frame").onclick = () => {
  let v = $("video");
  if (v.readyState < 2) return notify("当前帧尚未加载，请开始播放后再试");
  v.pause();
  draw(v);
};
let gifJob = null;
function mediaReady(media, event, signal) {
  return new Promise((resolve, reject) => {
    const clean = () => {
      clearTimeout(timeout);
      media.removeEventListener(event, done);
      media.removeEventListener("error", bad);
      signal.removeEventListener("abort", bad);
    };
    const done = () => {
      clean();
      resolve();
    };
    const bad = () => {
      clean();
      reject(
        Error(
          signal.aborted ? "已取消导出" : "视频读取失败，请换一段可播放的视频",
        ),
      );
    };
    const timeout = setTimeout(bad, 10000);
    media.addEventListener(event, done);
    media.addEventListener("error", bad);
    signal.addEventListener("abort", bad);
    if (signal.aborted) bad();
  });
}
$("gifCancel").onclick = () => gifJob?.abort();
$("gif").onclick = async () => {
  const source = $("video");
  if (source.readyState < 2) return notify("请等待视频加载完成");
  if (source.ended) return notify("请先定位到要导出的画面");
  const begin = source.currentTime,
    secs = +$("gifLength").value,
    fps = +$("gifRate").value;
  const v = document.createElement("video");
  source.pause();
  gifJob = new AbortController();
  const signal = gifJob.signal;
  $("gif").disabled = true;
  $("gifCancel").hidden = false;
  const url = source.src;
  try {
    const { GIFEncoder, quantize, applyPalette } = await import("./gif.mjs");
    const tmp = document.createElement("canvas"),
      ctx = tmp.getContext("2d", { willReadFrequently: true }),
      enc = GIFEncoder();
    v.muted = true;
    v.preload = "auto";
    v.playsInline = true;
    const ready = mediaReady(v, "loadeddata", signal);
    v.src = url;
    await ready;
    const scale = Math.min(
      1,
      +$("gifWidth").value / Math.max(v.videoWidth, v.videoHeight),
    );
    const w = (tmp.width = Math.max(1, Math.round(v.videoWidth * scale))),
      h = (tmp.height = Math.max(1, Math.round(v.videoHeight * scale)));
    const finite = Number.isFinite(v.duration);
    const length = finite ? Math.min(secs, v.duration - begin) : secs;
    if (length <= 0) throw Error("请把进度条移到视频结束之前");
    const planned = Math.ceil(length * fps);
    let frames = 0;
    // Seek to individual frames when a duration is known. Live WebM can have no seek index.
    if (!finite) {
      if (begin > 0.01) {
        const seek = mediaReady(v, "seeked", signal);
        v.currentTime = begin;
        await seek;
      }
      await v.play();
    }
    const wall = performance.now();
    for (let k = 0; k < planned; k++) {
      if (signal.aborted) return;
      const at = begin + k / fps;
      if (finite) {
        if (Math.abs(v.currentTime - at) > 0.0001) {
          const seek = mediaReady(v, "seeked", signal);
          v.currentTime = at;
          await seek;
        }
      } else {
        while (
          v.currentTime + 0.008 < at &&
          !v.ended &&
          !signal.aborted &&
          performance.now() - wall < secs * 1000 + 5000
        )
          await sleep(12);
        if (
          v.ended ||
          v.currentTime - begin >= secs ||
          performance.now() - wall >= secs * 1000 + 5000
        )
          break;
      }
      if (signal.aborted) return;
      ctx.drawImage(v, 0, 0, w, h);
      const data = ctx.getImageData(0, 0, w, h).data,
        pal = quantize(data, 128);
      const delay =
        10 * (Math.round(((k + 1) * 100) / fps) - Math.round((k * 100) / fps));
      enc.writeFrame(applyPalette(data, pal), w, h, { palette: pal, delay });
      frames++;
      $("gif").textContent = "编码 " + frames + " / " + planned;
      await sleep(0);
    }
    if (signal.aborted) return;
    if (!frames) throw Error("没有可导出的画面，请调整起始位置");
    enc.finish();
    save(
      new Blob([enc.bytes()], { type: "image/gif" }),
      "掠影-" + Date.now() + ".gif",
    );
    notify("已生成 " + frames + " 帧 · " + w + " × " + h + " px");
  } catch (err) {
    if (!signal.aborted) throw err;
  } finally {
    v.pause();
    v.removeAttribute("src");
    v.load();
    if (signal.aborted) notify("已取消导出");
    gifJob = null;
    $("gif").disabled = false;
    $("gifCancel").hidden = true;
    $("gif").textContent = "从当前帧导出 GIF";
  }
};
