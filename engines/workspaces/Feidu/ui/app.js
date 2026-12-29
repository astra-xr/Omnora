let latest,
  shown,
  ready = false,
  dirty = false,
  queue = [],
  running = false;
if (!sessionStorage.device)
  sessionStorage.device = Array.from(
    crypto.getRandomValues(new Uint8Array(24)),
    (n) => n.toString(16).padStart(2, "0"),
  ).join("");
$("host").hidden = guest;
$("open").hidden = !guest ? false : true;
$("join").hidden = !guest;
$("msg").oninput = () => (dirty = true);
$("post").onclick = async () => {
  await api("text", $("msg").value);
  dirty = false;
  notify("文本已发送");
  await refresh();
};
$("clear").onclick = () => {
  $("msg").value = "";
  $("post").click();
};
$("copy").onclick = () => copy($("msg").value);
$("load").onclick = () => {
  $("msg").value = latest;
  dirty = false;
  $("incoming").hidden = true;
};
let stopAt = 0;
function displayTime() {
  const target = $(guest ? "guestTime" : "hostTime");
  const left = Math.max(0, Math.ceil((stopAt - Date.now()) / 1000));
  target.textContent = left
    ? "剩余 " +
      [Math.floor(left / 3600), Math.floor(left / 60) % 60, left % 60]
        .map((n) => String(n).padStart(2, "0"))
        .join(":")
    : "分享已到期";
  target.classList.toggle("error", left < 60);
  $("extend").disabled = !left || left > 42300;
}
function updateDeadline(ms) {
  stopAt = ms < 0 ? 0 : Date.now() + ms;
  $("timeBar").hidden = guest || !stopAt;
  $("guestTime").hidden = !guest || !stopAt;
  displayTime();
}
setInterval(() => {
  if (stopAt) displayTime();
}, 500);
$("minutes").onchange = () => {
  $("customMinutes").hidden = $("minutes").value !== "custom";
  $("expireNote").hidden = $("minutes").value === "0";
};
$("extend").onclick = async () => {
  const fingerprint = $("fp").textContent;
  await api("extend?session=" + encodeURIComponent(fingerprint));
  await refresh();
  notify("已延长 15 分钟");
};
$("access").onchange = () => {
  const mode = $("access").value;
  $("quotaBox").hidden = mode !== "inbox";
  $("accessTip").textContent = {
    both: "配对后可互传文件、查看和修改共享文本。",
    readonly: "访客可查看和下载，不能上传或改写文本。",
    inbox: "访客仅能上传，无法浏览或下载电脑文件，也无法读取共享文本。",
  }[mode];
};
$("access").onchange();
function receipt(s) {
  $("receipt").hidden = !s.inboxOnly;
  $("textcard").hidden = s.inboxOnly;
  $("sharedCard").hidden = guest && s.inboxOnly;
  if (!s.inboxOnly) return;
  const { Received, Count, Limit } = s.receipt;
  $("receiptTotal").textContent =
    "已接收 " + Count + " 个文件 · " + size(Received);
  $("usage").hidden = !Limit;
  $("usage").value = Limit ? (Received + s.reserved) / Limit : 0;
  $("receiptLeft").textContent =
    (Limit
      ? "剩余 " +
        size(Math.max(0, Limit - Received - s.reserved)) +
        " / " +
        size(Limit)
      : "未设接收上限") +
    (s.reserved ? " · 传输中已预留 " + size(s.reserved) : "");
}
$("start").onclick = async () => {
  const mode = $("access").value;
  const quota = mode === "inbox" ? $("quota").valueAsNumber : 0;
  if (!Number.isInteger(quota) || quota < 0 || quota > 1048576)
    return notify("接收上限需为 0 到 1048576 的整数 MiB");

  const mins =
    $("minutes").value === "custom"
      ? $("customMinutes").valueAsNumber
      : Number($("minutes").value);
  if (
    !Number.isInteger(mins) ||
    mins < ($("minutes").value === "custom" ? 1 : 0) ||
    mins > 720
  )
    return notify("请输入 1 到 720 的整数分钟");

  if (
    mode !== "inbox" &&
    (sharedFiles.length || latest) &&
    !confirm("配对成功后，新设备可访问共享区已有的文件和文本。继续分享吗？")
  )
    return;
  await api(
    "share?ip=" +
      $("ip").value +
      "&mode=" +
      mode +
      "&quota=" +
      quota +
      "&minutes=" +
      mins,
  );
  refresh();
};
$("stop").onclick = async () => {
  await api("stop");
  refresh();
};
$("open").onclick = () => api("open");
$("cp").onclick = () => copy($("url").innerText);
for (let action of ["yes", "no"])
  $(action).onclick = async () => {
    await api("approve?allow=" + action + "&code=" + $("pin").textContent);
    refresh();
  };
function download(id, ids = "") {
  let form = el("form", "");
  form.action = "/api/get?id=" + id;
  form.method = "POST";
  for (let [name, value] of Object.entries({
    session: key,
    ids,
    device: sessionStorage.device,
  })) {
    const i = el("input", "");
    i.type = "hidden";
    i.name = name;
    i.value = value;
    form.append(i);
  }
  document.body.append(form);
  form.submit();
  form.remove();
}
async function refresh() {
  if (guest && !ready) {
    let code = await api("pair");
    if (code === "denied") {
      $("hint").innerText = "电脑已拒绝本次配对";
      $("code").innerText = "";
      return;
    }
    if (code !== "ok") {
      $("hint").innerText =
        code === "busy"
          ? "电脑正在与其他设备配对。"
          : "请在电脑上确认以下配对码";
      $("code").innerText = code === "busy" ? "" : code;
      return;
    }
    $("hint").innerText = "配对成功，正在读取分享设置…";
    $("code").innerText = "";
  }
  let s = await api("list");
  updateDeadline(s.remaining);
  ready = true;
  $("work").hidden = false;
  receipt(s);
  if (guest) {
    $("msg").placeholder = s.readOnly
      ? "等待电脑共享文本"
      : "粘贴链接、笔记或一段文字";
    $("hint").innerText = s.inboxOnly
      ? "已连接 · 仅可向电脑发送文件"
      : s.readOnly
        ? "已连接 · 访客只读"
        : "已连接，可双向传输";
    $("sendCard").hidden =
      $("post").hidden =
      $("clear").hidden =
      $("msg").readOnly =
        s.readOnly;
  }
  if (!guest) {
    if (!$("ip").options.length) {
      for (let ip of s.ips) $("ip").add(new Option(ip, ip));
      if (!s.ips.length) {
        $("start").disabled = true;
        $("ip").add(new Option("请连接局域网后重启", ""));
      }
    }
    $("state").innerText = s.peer
      ? "已连接"
      : s.lan.url
        ? "等待配对"
        : s.timedOut
          ? "已到期，分享已停止"
          : "未开启";
    if (s.inboxOnly) $("state").innerText += " · 仅接收";
    if (s.readOnly) $("state").innerText += " · 只读";
    $("link").hidden = !s.lan.url;
    $("config").hidden = !!s.lan.url;
    $("scan").hidden = !!s.peer || !!s.pending.Code;
    if ($("url").textContent !== (s.lan.url || "")) {
      $("url").textContent = s.lan.url || "";
      $("fp").textContent = s.lan.fp || "";
      if (s.lan.qr) $("qr").src = "data:image/png;base64," + s.lan.qr;
      else $("qr").removeAttribute("src");
    }
    $("peer").textContent = s.peer ? "已配对 · " + s.peer : "";
    $("ask").hidden = !s.pending.Code;
    $("device").textContent = s.pending.IP;
    $("pin").textContent = s.pending.Code;
  }
  $("note").innerText = s.inboxOnly
    ? guest
      ? "文件直接保存到电脑接收目录，已发送的文件不能撤回。"
      : "仅接收模式下，电脑暂存的文件对访客不可见。接收目录 " + s.inbox
    : guest
      ? "文件保存在电脑接收目录，打包保存可保留所选文件夹层级。"
      : "电脑发出的文件会暂存副本至退出。停止分享会清空共享文本，移出设备发来的文件。再次分享前请撤回电脑旧文件。接收目录 " +
        s.inbox;
  if (latest !== s.text) {
    latest = s.text;
    if (!dirty || latest === $("msg").value) $("load").onclick();
    else $("incoming").hidden = false;
  }
  if (shown === JSON.stringify(s.files)) return;
  shown = JSON.stringify(s.files);
  updateFiles(s.files);
}
async function tick() {
  try {
    await refresh();
    if (ready) await findPending();
  } catch (e) {
    if (guest) {
      $("receipt").hidden = $("work").hidden = $("textcard").hidden = true;
      $("hint").innerText =
        stopAt && Date.now() >= stopAt ? "分享已到期" : "分享已停止或连接中断";
      updateDeadline(-1);
      $("msg").value = "";
      latest = undefined;
      dirty = false;
      $("code").innerText = "";
      ready = false;
      hidePicture();
      checkedFiles.clear();
      clearVerify();
      shown = undefined;
      updateFiles([]);
    }
  }
  setTimeout(tick, 1600);
}
$("bundle").onclick = () => download("all");
const jobs = new Set();
const BLOCK = 4194304;
async function fingerprint(t) {
  const f = t.file;
  if (!crypto.subtle)
    throw Error("当前浏览器无法计算指纹，可关闭刷新续传后重新选择文件。");
  if (f.size > 2 ** 40) throw Error("单文件不能超过 1 TB");
  const digests = new Uint8Array(Math.ceil(f.size / BLOCK) * 32);
  for (let start = 0; start < f.size; start += BLOCK) {
    if (t.paused || t.cancelled) return null;
    const chunk = await f.slice(start, start + BLOCK).arrayBuffer();
    const block = await crypto.subtle.digest("SHA-256", chunk);
    digests.set(new Uint8Array(block), (start / BLOCK) * 32);
    t.state.textContent =
      "正在核对文件 · " +
      Math.min(100, Math.floor(((start + chunk.byteLength) * 100) / f.size)) +
      "%";
  }
  return [...new Uint8Array(await crypto.subtle.digest("SHA-256", digests))]
    .map((n) => n.toString(16).padStart(2, "0"))
    .join("");
}
let unfinishedSignature = "",
  checking = false;
async function findPending() {
  if (checking) return;
  checking = true;
  try {
    let old = await api("unfinished");
    const live = new Set([...jobs].map((t) => t.id));
    old = old.filter((f) => !live.has(f.ID));
    const sig = JSON.stringify(old);
    if (sig === unfinishedSignature) return;
    unfinishedSignature = sig;
    $("recovery").hidden = !old.length;
    $("pendingFiles").replaceChildren();
    for (const f of old) {
      const row = el("div", "", "row"),
        name = el("div", "", "grow");
      name.append(
        el("b", f.Relative || f.Name),
        el(
          "div",
          "已传 " +
            size(f.Offset) +
            " / " +
            size(f.Size) +
            (f.Checked ? "" : " · 未启用校验，请移除后重新发送"),
          "sub",
        ),
      );
      row.append(name);
      if (f.Checked) {
        const picker = el("input", "");
        picker.type = "file";
        picker.hidden = true;
        picker.onchange = () => {
          const original = picker.files[0];
          picker.value = "";
          if (!original) return;
          if (original.size !== f.Size)
            return notify("大小与原文件不同，已保留原进度");
          enqueue([original], f);
          row.remove();
          $("recovery").hidden = !$("pendingFiles").childElementCount;
          unfinishedSignature = "";
        };
        row.append(
          picker,
          btn("选择原文件继续", () => picker.click()),
        );
      }
      row.append(
        btn("移除", async () => {
          if (!confirm("移除此任务及其未传完的临时数据？")) return;
          await api("cancel?id=" + f.ID);
          await findPending();
        }),
      );
      $("pendingFiles").append(row);
    }
  } finally {
    checking = false;
  }
}

let current = null;
function summary() {
  const n = [...jobs].filter((t) => t.failed).length;
  $("qbar").hidden = !jobs.size;
  $("retry").hidden = !n;
  $("summary").textContent = "剩余 " + jobs.size + " 项 · 失败 " + n + " 项";
}
function resume(t) {
  t.failed = t.paused = false;
  t.state.className = "";
  t.state.innerText = "等待传输";
  t.control.innerText = "暂停";
  if (!queue.includes(t) && current !== t) queue.push(t);
  summary();
  drain();
}
$("retry").onclick = () => {
  for (const t of jobs) if (t.failed) resume(t);
};
function enqueue(list, restore = null, force = false) {
  for (const file of list) {
    const row = el("div", "", "row"),
      desc = el("div", "", "grow"),
      bar = el("progress", ""),
      state = el("small", size(file.size)),
      control = btn("暂停", () => {});
    const t = {
      file,
      row,
      state,
      bar,
      control,
      restore,
      id: restore?.ID,
      check: !force && !restore && $("skipSame").checked,
      verify: !!restore || ($("safeResume").checked && file.size > BLOCK),
    };
    bar.max = file.size || 1;
    bar.value = restore?.Offset || 0;
    desc.append(el("div", uploadPath(file) || file.name), state, bar);
    control.onclick = () => {
      if (t.paused) resume(t);
      else {
        t.paused = true;
        t.stopCheck?.();
        t.control.innerText = "继续";
        state.innerText = t === current ? "暂停中，等待当前分块完成" : "已暂停";
      }
    };
    row.append(
      desc,
      control,
      btn("取消", async () => {
        t.cancelled = true;
        t.stopCheck?.();
        t.abort?.abort();
        jobs.delete(t);
        row.remove();
        summary();
        if (t.id && !t.restore) await api("cancel?id=" + t.id);
      }),
    );
    $("jobs").append(row);
    jobs.add(t);
    queue.push(t);
  }
  summary();
  drain();
}
async function transmit(t) {
  const f = t.file;
  if (t.check && !t.id && !t.request && (await uploadCheck.skip(t))) return;
  if (t.verify && !t.proof) {
    t.proof = await fingerprint(t);
    if (!t.proof || t.cancelled || t.paused) return;
  }
  for (let attempt = 0; attempt < 3; attempt++) {
    if (t.paused || t.cancelled) return;
    try {
      const s = await api("new", {
        name: f.name,
        relative: uploadPath(f),
        size: f.size,
        resume: t.id,
        manifest: t.proof,
        request: (t.request ??= Array.from(
          crypto.getRandomValues(new Uint8Array(16)),
        ).join("-")),
      });
      t.id = s.id;
      t.restore = null;
      t.bar.value = s.offset;
      if (t.cancelled) {
        await api("cancel?id=" + t.id);
        return;
      }
      const initial = s.offset,
        begin = performance.now();
      while (!s.done) {
        if (t.paused || t.cancelled) return;
        t.abort = new AbortController();
        const timeout = setTimeout(() => t.abort.abort(), 90000);
        try {
          s.offset = await api(
            "chunk?id=" + s.id + "&offset=" + s.offset,
            f.slice(s.offset, s.offset + 4194304),
            "json",
            t.abort.signal,
          );
        } finally {
          clearTimeout(timeout);
        }
        t.bar.value = s.offset;
        let speed =
          ((s.offset - initial) * 1000) /
          Math.max(1, performance.now() - begin);
        t.state.textContent =
          size(s.offset) +
          " / " +
          size(f.size) +
          " · " +
          size(Math.round(speed)) +
          "/s · 约 " +
          Math.ceil((f.size - s.offset) / Math.max(speed, 1)) +
          " 秒";
        s.done = s.offset === f.size;
      }
      uploadCheck.done(t);
      jobs.delete(t);
      t.row.remove();
      refresh().catch(() => {});
      return;
    } catch (e) {
      if (t.cancelled) return;
      if (attempt === 2 || !(e instanceof TypeError || e.name === "AbortError"))
        throw e;
      t.state.textContent = "连接中断，正在重连 " + (attempt + 1) + "/2";
      await new Promise((r) => setTimeout(r, 900 * (attempt + 1)));
    }
  }
}
async function drain() {
  if (running) return;
  running = true;
  while (queue.length) {
    const t = (current = queue.shift());
    if (t.paused || t.cancelled) continue;
    try {
      t.state.textContent = "正在发送 " + size(t.file.size);
      await transmit(t);
      if (t.paused) t.state.innerText = "已暂停";
    } catch (e) {
      if (t.restore) {
        t.row.remove();
        jobs.delete(t);
        unfinishedSignature = "";
        notify(e.message);
        findPending().catch(() => {});
        continue;
      }
      t.paused = t.failed = true;
      t.state.innerText =
        e instanceof TypeError ? "连接中断，请确认网络后重试" : e.message;
      t.state.className = "error";
      t.control.textContent = "重试";
    } finally {
      current = null;
      summary();
    }
  }
  current = null;
  running = false;
}
for (let id of ["file", "folder"])
  $(id).onchange = (e) => {
    enqueue(e.target.files);
    e.target.value = "";
  };
$("drop").ondragover = (e) => {
  e.preventDefault();
  $("drop").classList.add("over");
};
$("drop").ondragleave = () => $("drop").classList.remove("over");
$("drop").ondrop = (e) => {
  e.preventDefault();
  $("drop").ondragleave();
  handleDrop(e.dataTransfer);
};

tick();
let folderScan = null;
$("folderCancel").onclick = () => folderScan?.abort();
async function handleDrop(data) {
  if (folderScan) return notify("正在读取文件夹，请稍候");
  const entries = Array.from(data.items || [])
    .filter((i) => i.kind === "file")
    .map((i) => i.webkitGetAsEntry?.());
  if (!entries.some((e) => e?.isDirectory)) return enqueue(data.files);
  if (entries.some((e) => !e))
    return notify("有项目无法读取，请改用选择文件夹");
  const signal = (folderScan = new AbortController()).signal;
  $("scanFolder").hidden = false;
  $("folderProgress").textContent = "正在读取目录…";
  try {
    const files = await readDropped(
      entries,
      signal,
      (n) => ($("folderProgress").textContent = "已找到 " + n + " 个文件"),
    );
    if (!files.length) return notify("目录中没有文件");
    if (
      confirm(
        "共 " +
          files.length +
          " 个文件，合计 " +
          size(files.reduce((a, f) => a + f.size, 0)) +
          "。发送整个目录及其中的子文件？",
      )
    )
      enqueue(files);
  } catch (e) {
    notify(
      signal.aborted
        ? "已取消读取，没有发送文件"
        : (e instanceof DOMException
            ? "目录读取失败，请检查访问权限"
            : e.message) + "。本次拖入未发送",
    );
  } finally {
    folderScan = null;
    $("scanFolder").hidden = true;
  }
}
