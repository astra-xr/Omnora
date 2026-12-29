(() => {
  const source = $("video");
  let job = null;
  const message = (s, error = false) => {
    const el = $("clipState");
    el.textContent = s;
    el.classList.toggle("error", error);
  };
  const params = () =>
    clipRange(
      $("clipStart").valueAsNumber,
      $("clipEnd").valueAsNumber,
      source.duration,
    );
  function describe() {
    if (job) return;
    try {
      message("片段时长 " + params().length.toFixed(2) + " 秒");
    } catch (e) {
      message(e.message, true);
    }
  }
  source.addEventListener("loadedmetadata", () => {
    $("clipStart").value = 0;
    $("clipEnd").value = Number.isFinite(source.duration)
      ? Math.min(600, Math.floor(source.duration * 1000) / 1000)
      : "";
    if ($("clipEnd").value) describe();
    else message("时长未知，请播放后标记终点");
  });
  for (const name of ["clipStart", "clipEnd"]) $(name).oninput = describe;
  function mark(id) {
    if (source.readyState < 1) return message("请等待视频加载", true);
    $(id).value = Math.floor(source.currentTime * 1000) / 1000;
    describe();
  }
  $("markIn").onclick = () => mark("clipStart");
  $("markOut").onclick = () => mark("clipEnd");
  $("clipCancel").onclick = () => job?.abort();
  function lock(v) {
    for (const k of [
      "framesSave",
      "clipPreview",
      "clipSave",
      "clipStart",
      "clipEnd",
      "markIn",
      "markOut",
      "clipSilent",
      "begin",
      "localVideo",
      "gif",
      "record",
    ])
      $(k).disabled = v;
    $("clipProgress").hidden = $("clipCancel").hidden = !v;
    if (v) $("clipPanel").open = true;
    if (v) $("clipProgress").value = 0;
  }
  async function seek(v, at, signal) {
    if (Math.abs(v.currentTime - at) < 0.001 && !v.ended) return;
    const done = mediaReady(v, "seeked", signal);
    v.currentTime = at;
    await done;
    if (Math.abs(v.currentTime - at) > 0.08)
      throw Error("无法定位到指定时间，请检查视频索引");
  }
  async function run(exporting) {
    if (job || gifJob || $("begin").disabled)
      return message("请先结束录制或 GIF 导出", true);
    if (source.readyState < 2)
      return message("视频尚未加载完成或无法解码", true);
    let range;
    try {
      range = params();
    } catch (e) {
      return message(e.message, true);
    }
    const { start, end, length } = range;
    const v = exporting ? document.createElement("video") : source;
    const chunks = [];
    let stream,
      detector,
      audioEngine,
      frameLoop,
      writer,
      bytes = 0,
      failure = "",
      hasAudio = false,
      finished;
    const controller = (job = new AbortController()),
      signal = controller.signal;
    const onHidden = () => {
      if (document.hidden && exporting) {
        failure = "窗口已转到后台，已停止导出";
        controller.abort();
      }
    };
    document.addEventListener("visibilitychange", onHidden);
    signal.addEventListener("abort", () => v.pause(), { once: true });
    const oldSpeed = source.playbackRate;
    source.pause();
    lock(true);
    message("正在定位起点…");
    try {
      if (exporting) {
        if (document.hidden) throw Error("请保持窗口在前台");
        if (!v.captureStream || !window.MediaRecorder)
          throw Error("当前浏览器不能导出片段，请使用桌面版 Edge 或 Chrome");
        v.preload = "auto";
        v.muted = true;
        v.playsInline = true;
        const ready = mediaReady(v, "loadeddata", signal);
        v.src = source.src;
        await ready;
      }
      v.playbackRate = 1;
      await seek(v, start, signal);
      if (exporting) {
        const canvas = document.createElement("canvas");
        canvas.width = v.videoWidth;
        canvas.height = v.videoHeight;
        const ctx = canvas.getContext("2d", { alpha: false });
        if (!ctx || !v.videoWidth) throw Error("未读取到可导出的视频轨道");
        const drawFrame = () => ctx.drawImage(v, 0, 0);
        drawFrame();
        stream = canvas.captureStream(30);
        const video = stream.getVideoTracks(),
          audio = [];
        detector = v.captureStream();
        hasAudio =
          !$("clipSilent").checked && detector.getAudioTracks().length > 0;
        if (hasAudio) {
          audioEngine = new AudioContext();
          const dest = audioEngine.createMediaStreamDestination();
          audioEngine.createMediaElementSource(v).connect(dest);
          await Promise.race([
            audioEngine.resume(),
            sleep(4000).then(() => {
              throw Error("浏览器未能启用音轨，可尝试静音导出");
            }),
          ]);
          v.muted = false;
          audio.push(...dest.stream.getAudioTracks());
        }
        if (signal.aborted) throw Error("已取消");
        frameLoop = setInterval(drawFrame, 1000 / 30);
        const format = [
          "video/webm;codecs=vp8" + (hasAudio ? ",opus" : ""),
          "video/webm",
        ].find((t) => MediaRecorder.isTypeSupported(t));
        if (!format) throw Error("当前浏览器不支持 WebM 编码");
        writer = new MediaRecorder(new MediaStream([...video, ...audio]), {
          mimeType: format,
          videoBitsPerSecond: 6000000,
        });
        writer.ondataavailable = ({ data }) => {
          if (!data.size || signal.aborted || failure) return;
          bytes += data.size;
          if (bytes > 256 * 1048576) {
            failure = "导出超过 256 MiB，请缩短片段";
            return;
          }
          chunks.push(data);
        };
        writer.onerror = () => {
          failure = "视频编码失败，请尝试缩短片段";
        };
        finished = new Promise((resolve) => {
          writer.onstop = resolve;
        });
        writer.start(500);
      }
      await v.play();
      const wall = performance.now();
      while (!signal.aborted && !failure && !v.ended && v.currentTime < end) {
        if (v.error) throw Error("视频读取中断，未保存文件");
        if (performance.now() - wall > length * 1000 + 12000)
          throw Error("片段播放超时，请检查源文件");
        if (!exporting && (v.paused || v.seeking)) throw Error("已停止预览");
        if (
          exporting &&
          (document.hidden || v.paused || writer.state === "inactive")
        )
          throw Error("导出被中断，请保持窗口在前台");
        const elapsed = Math.max(0, v.currentTime - start);
        $("clipProgress").value = elapsed / length;
        message(
          (exporting ? "正在导出 " : "正在预览 ") +
            elapsed.toFixed(1) +
            " / " +
            length.toFixed(2) +
            " 秒",
        );
        await sleep(20);
      }
      if (signal.aborted) throw Error("已取消");
      if (failure) throw Error(failure);
      if (v.currentTime < end - 0.1)
        throw Error("原视频提前结束，请重新标记终点");
      if (exporting) {
        if (writer.state !== "inactive") writer.stop();
        v.pause();
        await Promise.race([
          finished,
          sleep(5000).then(() => {
            throw Error("编码未完成，请缩短片段");
          }),
        ]);
        if (signal.aborted) throw Error("已取消");
        if (failure || !bytes)
          throw Error(failure || "未收到有效片段，请重新选择时间");
        save(
          new Blob(chunks, { type: "video/webm" }),
          "掠影-片段-" + Date.now() + ".webm",
        );
        message(
          "已导出 · " + (hasAudio ? "含音轨" : "无音轨") + " · " + size(bytes),
        );
      } else message("预览结束");
    } catch (e) {
      message(
        failure || (signal.aborted ? "已取消，未保存片段" : e.message),
        !!failure || !signal.aborted,
      );
    } finally {
      document.removeEventListener("visibilitychange", onHidden);
      if (writer && writer.state !== "inactive") writer.stop();
      v.pause();
      if (exporting) {
        clearInterval(frameLoop);
        release(detector);
        release(stream);
        release(writer?.stream);
        audioEngine?.close();
        v.removeAttribute("src");
        v.load();
      } else source.playbackRate = oldSpeed;
      lock(false);
      job = null;
    }
  }
  $("clipPanel").ontoggle = () => {
    if (job && !$("clipPanel").open) $("clipPanel").open = true;
  };
  $("clipSave").onclick = () => run(true);
  $("clipPreview").onclick = () => run(false);
  window.addEventListener("beforeunload", (e) => {
    if (job) {
      e.preventDefault();
      e.returnValue = true;
    }
  });
})();
