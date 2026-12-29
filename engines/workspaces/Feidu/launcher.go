package main

import (
	"crypto/rand"
	"embed"
	"encoding/hex"
	"encoding/json"
	"io/fs"
	"net/http"
	"omnora/workspaces/host"
	"os"
	"path/filepath"
	"strings"
	"time"
)

//go:embed ui
var assets embed.FS

func secret() string { var b [24]byte; rand.Read(b[:]); return hex.EncodeToString(b[:]) }
func send(w http.ResponseWriter, data any) {
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(data)
}
func fail(w http.ResponseWriter, s string) { http.Error(w, s, 400) }
func decode(w http.ResponseWriter, r *http.Request, d any) bool {
	if json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20)).Decode(d) != nil {
		fail(w, "请求内容无效或超过 1 MB")
		return false
	}
	return true
}
func site(addr string, api http.Handler, check func(*http.Request) bool, https bool) http.Handler {
	root, _ := fs.Sub(assets, "ui")
	static := http.FileServer(http.FS(root))
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != addr {
			http.Error(w, "地址不匹配", 403)
			return
		}
		h := w.Header()
		h.Set("Referrer-Policy", "same-origin")
		h.Set("X-Content-Type-Options", "nosniff")
		h.Set("Cache-Control", "no-store")
		h.Set("X-Frame-Options", "DENY")
		h.Set("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; media-src 'self' blob:; worker-src 'self' blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
		if strings.HasPrefix(r.URL.Path, "/api/") {
			scheme := "http://"
			if https {
				scheme = "https://"
			}
			if origin := r.Header.Get("Origin"); origin != "" && origin != scheme+addr {
				http.Error(w, "仅允许当前窗口操作", 403)
				return
			}
			if r.URL.Path == "/api/get" && r.Method == "POST" && r.Header.Get("Content-Type") == "application/x-www-form-urlencoded" {
				r.Body = http.MaxBytesReader(w, r.Body, 65536)
				r.Header.Set("X-Session", r.PostFormValue("session"))
				r.Header.Set("X-Device", r.PostFormValue("device"))
			}
			if !check(r) {
				http.Error(w, "连接已失效，请重新打开", 403)
				return
			}
			api.ServeHTTP(w, r)
			return
		}
		if !https && r.URL.Path == "/omnora.css" {
			host.Style(w)
			return
		}
		switch filepath.Ext(r.URL.Path) {
		case ".js", ".mjs":
			h.Set("Content-Type", "text/javascript; charset=utf-8")
		case ".css":
			h.Set("Content-Type", "text/css; charset=utf-8")
		case ".svg":
			h.Set("Content-Type", "image/svg+xml")
		}
		static.ServeHTTP(w, r)
	})
}
func server(h http.Handler) *http.Server {
	return &http.Server{Handler: h, ReadHeaderTimeout: 10 * time.Second, IdleTimeout: 50 * time.Second, MaxHeaderBytes: 32768}
}
func main() { os.Exit(host.Run("Feidu", secret(), site, initApp, shutdownApp, server)) }
