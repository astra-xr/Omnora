// Only compare completed uploads from this sender. An inbox never exposes its directory.
function sameUpload(files, side, bytes, digest) {
  return files?.find(
    (f) =>
      f.From === side &&
      f.Size === bytes &&
      f.Hash === digest &&
      /^[a-f0-9]{64}$/.test(digest),
  );
}
if (typeof module !== "undefined") module.exports = sameUpload;
else {
  const sent = new Map(),
    skipped = new Map();
  function update() {
    $("skipLog").hidden = !skipped.size;
    let total = 0;
    for (const f of skipped.values()) total += f.size;
    $("skipSummary").textContent =
      "已跳过 " + skipped.size + " 项 · 节省 " + size(total);
  }
  $("skipClear").onclick = () => {
    skipped.clear();
    $("skipRows").replaceChildren();
    update();
  };
  const inspect = (t) =>
    new Promise((resolve, reject) => {
      const worker = new Worker("verify-worker.js");
      function finish(value, error) {
        worker.terminate();
        t.stopCheck = null;
        error ? reject(error) : resolve(value);
      }
      t.stopCheck = () => finish(null);
      worker.onerror = (e) => {
        e.preventDefault();
        finish(null, Error("无法启动查重，请重新选择文件或关闭查重"));
      };
      worker.onmessage = ({ data }) => {
        if (data.result) {
          if (!data.result[0])
            return finish(null, Error("读取文件失败，请确认原文件仍可访问"));
          t.proof = data.manifest;
          return finish(data.result[0]);
        }
        t.state.textContent =
          "正在查重 · " + Math.floor((data.bytes * 100) / t.file.size) + "%";
      };
      try {
        worker.postMessage({ files: [t.file], proof: t.verify });
      } catch (e) {
        finish(null, e);
      }
    });
  window.uploadCheck = {
    async skip(t) {
      const f = t.file;
      if (f.size > 2 ** 40) throw Error("单文件不能超过 1 TB");
      t.state.textContent = "正在查重";
      const digest = await inspect(t);
      if (!digest || t.cancelled || t.paused) return true;
      const info = await api("list");
      if (t.cancelled || t.paused) return true;
      t.inboxDigest = guest && info.inboxOnly ? f.size + ":" + digest : null;
      const match = t.inboxDigest
        ? sent.get(t.inboxDigest)
        : sameUpload(info.files, guest ? "设备" : "电脑", f.size, digest);
      if (!match) return false;
      jobs.delete(t);
      t.row.remove();
      const row = el("div", "", "row"),
        desc = el("div", "", "grow");
      desc.append(
        el("div", uploadPath(f) || f.name),
        el(
          "small",
          "内容与「" +
            (match.Relative || match.Name) +
            "」相同 · " +
            size(f.size),
        ),
      );
      row.append(
        desc,
        btn("仍然发送", () => {
          skipped.delete(row);
          row.remove();
          update();
          enqueue([f], null, true);
        }),
      );
      skipped.set(row, f);
      $("skipRows").append(row);
      update();
      return true;
    },
    done(t) {
      if (t.inboxDigest)
        sent.set(t.inboxDigest, {
          Name: uploadPath(t.file) || t.file.name,
        });
    },
  };
}
