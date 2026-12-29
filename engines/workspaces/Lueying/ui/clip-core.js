function clipRange(start, end, duration) {
  if (
    !Number.isFinite(start) ||
    !Number.isFinite(end) ||
    start < 0 ||
    end <= start
  )
    throw Error("请填写有效的起点和终点，终点必须晚于起点");
  if (Number.isFinite(duration) && end > duration + 0.001)
    throw Error("终点超过视频时长 " + duration.toFixed(2) + " 秒");
  if (Number.isFinite(duration)) end = Math.min(end, duration);
  const length = end - start;
  if (length < 0.25 - 1e-6 || length > 600)
    throw Error("片段时长需在 0.25 到 600 秒之间");
  return { start, end, length };
}
if (typeof module !== "undefined") module.exports = clipRange;
