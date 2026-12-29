package main

import (
	"fmt"
	"net/http"
	"strconv"
	"time"
)

// All expiry state belongs to the current LAN session and is guarded by mu.
var deadline time.Time
var expiryTimer *time.Timer
var timedOut bool
var shareMinute = time.Minute

func shareLimit(raw string) (time.Duration, error) {
	if raw == "" || raw == "0" {
		return 0, nil
	}
	n, err := strconv.Atoi(raw)
	if err != nil || n < 1 || n > 720 {
		return 0, fmt.Errorf("分享时长应为 1 到 720 分钟，或选择手动停止")
	}
	return time.Duration(n) * shareMinute, nil
}
func expiredLocked() bool {
	return !deadline.IsZero() && !time.Now().Round(0).Before(deadline)
}
func remainingLocked() int64 {
	if deadline.IsZero() {
		return -1
	}
	return max(0, time.Until(deadline).Milliseconds())
}
func scheduleLocked(end time.Time) {
	if expiryTimer != nil {
		expiryTimer.Stop()
		expiryTimer = nil
	}
	deadline = end.Round(0)
	if deadline.IsZero() {
		return
	}
	// Recheck wall time periodically so sleeping through expiry cannot renew access.
	key := invite
	expiryTimer = time.AfterFunc(min(time.Until(deadline), 5*time.Second), func() { stopSession(key) })
}
func extendShare(w http.ResponseWriter, r *http.Request) {
	mu.Lock()
	defer mu.Unlock()
	if lan == nil || deadline.IsZero() || expiredLocked() || r.URL.Query().Get("session") != info["fp"] {
		fail(w, "分享已失效或未设置时限，请刷新后重试")
		return
	}
	end := deadline.Add(15 * time.Minute)
	if end.After(time.Now().Add(12 * time.Hour)) {
		fail(w, "剩余时长不能超过 12 小时")
		return
	}
	scheduleLocked(end)
	send(w, true)
}
