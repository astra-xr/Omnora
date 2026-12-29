package main

import (
	"bytes"
	"context"
	"fmt"
	"image/png"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"time"
)

var snaps = make(chan []byte, 1)
var hotkey = make(chan bool, 1)

func shutdownApp() {}
func initApp(m *http.ServeMux) {
	home, _ := os.UserHomeDir()
	registerRecords(m, filepath.Join(home, "Videos", "Lueying"))
	go listenHotkey()
	status := <-hotkey
	m.HandleFunc("POST /api/snap", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "image/png")
		select {
		case b := <-snaps:
			w.Write(b)
		default:
			if status {
				w.WriteHeader(204)
			} else {
				w.WriteHeader(205)
			}
		}
	})
	m.HandleFunc("POST /api/ocr", func(w http.ResponseWriter, r *http.Request) {
		if runtime.GOOS != "windows" {
			fail(w, "需要 Windows 系统的 OCR 语言包")
			return
		}
		img, err := png.Decode(http.MaxBytesReader(w, r.Body, 40<<20))
		if err != nil {
			fail(w, "仅支持 40 MB 以内的 PNG")
			return
		}
		tmp, err := os.CreateTemp("", "Lueying-*.png")
		if err != nil {
			fail(w, err.Error())
			return
		}
		defer os.Remove(tmp.Name())
		err = png.Encode(tmp, img)
		tmp.Close()
		if err != nil {
			fail(w, err.Error())
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 50*time.Second)
		defer cancel()
		script, _ := assets.ReadFile("ui/ocr.ps1")
		cmd := exec.CommandContext(ctx, filepath.Join(os.Getenv("SystemRoot"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile", "-NonInteractive", "-Command", string(script))
		cmd.Env = append(os.Environ(), "LUEYING_OCR="+tmp.Name())
		hide(cmd)
		var log bytes.Buffer
		cmd.Stderr = &log
		out, e := cmd.Output()
		if e != nil {
			fail(w, fmt.Sprintf("系统识别失败，请确认安装 Windows OCR 语言包，或将图片裁小。%v", e))
			return
		}
		send(w, string(out))
	})
}
