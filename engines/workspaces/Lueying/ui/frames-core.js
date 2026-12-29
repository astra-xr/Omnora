// Plan in milliseconds, including the start and excluding the end.
function planFrames(start, end, duration, mode, value) {
  const ms = (n) => Math.round(n * 1000);
  if (
    !Number.isFinite(start) ||
    !Number.isFinite(end) ||
    start < 0 ||
    end <= start ||
    end > 86400
  )
    throw Error("请填写有效起止时间，终点需晚于起点且不超过 24 小时");
  if (Number.isFinite(duration) && end > duration + 0.001)
    throw Error("终点超过视频时长 " + duration.toFixed(3) + " 秒");
  if (!Number.isFinite(duration) && end > 600)
    throw Error("无索引录像仅支持前 600 秒内截帧");
  const a = ms(start),
    len = ms(end) - a;
  if (len < 40) throw Error("截帧范围至少为 0.04 秒");
  if (!Number.isFinite(value) || value <= 0)
    throw Error("请填写有效的张数或间隔");
  if (mode === "count" && !Number.isInteger(value))
    throw Error("张数必须是整数");
  const step = mode === "count" ? len / value : ms(value);
  const n = mode === "count" ? value : Math.ceil(len / step);
  if (n > 100 && step >= 40)
    throw Error("本次计划 " + n + " 张，最多 100 张，请减少张数或增大间隔");
  if (step < 40) throw Error("相邻截帧时间至少间隔 0.04 秒");
  return Array.from({ length: n }, (_, i) => (a + Math.floor(i * step)) / 1000);
}
function frameStamp(sec) {
  const t = Math.round(sec * 1000),
    pad = (n) => String(n).padStart(2, "0");
  return (
    [
      Math.floor(t / 3600000),
      Math.floor(t / 60000) % 60,
      Math.floor(t / 1000) % 60,
    ]
      .map(pad)
      .join(":") +
    "." +
    String(t % 1000).padStart(3, "0")
  );
}
if (typeof module !== "undefined") module.exports = { planFrames, frameStamp };
