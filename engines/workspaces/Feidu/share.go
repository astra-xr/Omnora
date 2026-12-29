package main

import (
	"fmt"
	"image"
	_ "image/gif"
	_ "image/jpeg"
	_ "image/png"
	"net/http"
	"os"
	"strings"
	"time"
)

// The host selects one access mode when starting a new sharing session.
func allowGuest(path, mode string) bool {
	switch path {
	case "/api/pair", "/api/list", "/api/unfinished":
		return mode == "both" || mode == "readonly" || mode == "inbox"
	case "/api/get", "/api/preview":
		return mode == "readonly" || mode == "both"
	case "/api/new", "/api/chunk", "/api/cancel":
		return mode == "inbox" || mode == "both"
	case "/api/text", "/api/remove":
		return mode == "both"
	}
	return false
}

// A stale selection must never expand into an export of the entire share.
func selection(snapshot []entry, raw string) ([]entry, error) {
	if raw == "" {
		return nil, fmt.Errorf("请勾选文件")
	}
	ids := strings.Split(raw, ",")
	if len(ids) > 1000 {
		return nil, fmt.Errorf("每次最多勾选 1000 个文件")
	}
	wanted := make(map[string]bool, len(ids))
	for _, id := range ids {
		if id == "" || wanted[id] {
			return nil, fmt.Errorf("勾选项无效或重复")
		}
		wanted[id] = true
	}
	picked := make([]entry, 0, len(ids))
	for _, v := range snapshot {
		if wanted[v.ID] {
			picked = append(picked, v)
		}
	}
	if len(picked) != len(ids) {
		return nil, fmt.Errorf("有文件已撤回，请刷新后重新勾选")
	}
	return picked, nil
}
func preview(w http.ResponseWriter, r *http.Request) {
	id := r.URL.Query().Get("id")
	mu.Lock()
	var found entry
	for _, v := range files {
		if v.ID == id {
			found = v
			break
		}
	}
	mu.Unlock()
	if found.ID == "" {
		fail(w, "文件已撤回")
		return
	}
	f, err := os.Open(found.path)
	if err != nil {
		fail(w, "文件不可用")
		return
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil || !st.Mode().IsRegular() || st.Size() != found.Size || st.Size() > 16<<20 {
		fail(w, "文件已变化或超过 16 MiB，无法预览")
		return
	}
	cfg, kind, err := image.DecodeConfig(f)
	if err != nil || cfg.Width <= 0 || cfg.Height <= 0 || int64(cfg.Width)*int64(cfg.Height) > 32000000 {
		fail(w, "仅支持 3200 万像素以内的 PNG、JPEG 或 GIF")
		return
	}
	w.Header().Set("Content-Type", "image/"+kind)
	http.ServeContent(w, r, "preview", time.Time{}, f)
}
