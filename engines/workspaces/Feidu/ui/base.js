const $ = (id) => document.getElementById(id),
  guest = location.protocol === "https:",
  key = location.hash.slice(1) || sessionStorage.getItem("auth");
if (key) sessionStorage.setItem("auth", key);
history.replaceState(null, "", location.pathname);
async function api(route, data = {}, kind = "json", signal) {
  const r = await fetch("/api/" + route, {
    method: "POST",
    headers: {
      "X-Session": key || "",
      "X-Device": sessionStorage.device || "",
    },
    body: data instanceof Blob ? data : JSON.stringify(data),
    signal,
  });
  if (!r.ok) throw Error((await r.text()).trim() || "请求失败");
  return r[kind]();
}
function notify(s) {
  $("toast").innerText = s;
  $("toast").hidden = false;
  clearTimeout(window.nt);
  window.nt = setTimeout(() => ($("toast").hidden = true), 5000);
}
function save(blob, name) {
  let a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}
function el(tag, txt, cls = "") {
  let obj = document.createElement(tag);
  obj.textContent = txt;
  obj.className = cls;
  return obj;
}
function btn(label, fn) {
  let b = el("button", label);
  b.onclick = fn;
  return b;
}
function size(n) {
  return n < 1024
    ? n + " B"
    : n < 1048576
      ? (n / 1024).toFixed(1) + " KB"
      : (n / 1048576).toFixed(2) + " MB";
}
async function copy(t) {
  try {
    await navigator.clipboard.writeText(t);
    notify("已复制");
  } catch {
    prompt("请手动复制", t);
  }
}
window.onunhandledrejection = (e) =>
  notify(e.reason.message || String(e.reason));
if (!guest) {
  setInterval(
    () => api("ping").catch(() => notify("本地服务已断开，请重新打开程序")),
    20000,
  );
  $("quit").onclick = async () => {
    if (confirm("退出将停止当前任务，确定退出？")) {
      await api("exit");
      document.body.innerText = "服务已停止，可以关闭窗口。";
      window.close();
    }
  };
} else $("quit").hidden = true;

if (!guest) {
  api("ping").catch(() => notify("无法连接本地服务，请重新启动"));
  window.addEventListener("pagehide", () => {
    fetch("/api/leaving", {
      method: "POST",
      headers: { "X-Session": key },
      keepalive: true,
    }).catch(() => {});
  });
}

// Signal a loaded, authenticated desktop window. Only the dedicated
// integration probe requests a graceful exit of its own test instance.
if (!guest) window.addEventListener("load", async () => {
  if (await api("ready")) {
    setTimeout(async () => {
      await api("exit");
      window.close();
    }, 1800);
  }
}, { once: true });
