package main

import (
	"biliglow/douyin"
	"context"
	"crypto/rand"
	"embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync/atomic"
	"time"
)

//go:embed ui/*
var ui embed.FS

type service struct {
	locations           atomic.Pointer[movePlan]
	q                   *queue
	preferred, initial  string
	host, token, config string
	ready               atomic.Bool
	touched             atomic.Int64
	closing, picking    atomic.Bool
}

func settings() (dir, path, pref string) {
	pref = "edge"
	home, _ := os.UserHomeDir()
	dir = filepath.Join(home, "Downloads", "拾光")
	base, e := os.UserConfigDir()
	if e != nil {
		return dir, "", pref
	}
	path = filepath.Join(base, "BiliGlow", "settings.json")
	if b, e := os.ReadFile(path); e == nil {
		var d preferences
		if json.Unmarshal(b, &d) == nil {
			if filepath.IsAbs(d.Dir) {
				dir = d.Dir
			}
			if knownBrowser(d.Browser) {
				pref = d.Browser
			}
		}
	}
	return
}
func (s *service) mark() { s.touched.Store(time.Now().Unix()); s.closing.Store(false) }
func (s *service) chooseDir() error {
	if !s.picking.CompareAndSwap(false, true) {
		return errors.New("文件夹窗口已打开")
	}
	defer s.picking.Store(false)
	dir, e := pickFolder("选择视频保存文件夹")
	if e != nil || dir == "" {
		return e
	}
	if info, e := os.Stat(dir); !filepath.IsAbs(dir) || e != nil || !info.IsDir() {
		return errors.New("请选择可以访问的文件夹")
	}
	s.q.mu.Lock()
	s.q.dir = filepath.Clean(dir)
	defer s.q.mu.Unlock()
	return s.persist(s.preferred)
}
func (s *service) openDir(k int) error {
	state := s.q.snapshot()
	dir := state.Dir
	if k != 0 {
		dir = ""
		for _, j := range state.Jobs {
			if j.Key == k {
				dir = j.Dir
				if j.File != "" {
					dir = filepath.Dir(filepath.Join(j.Dir, j.File))
				}
				break
			}
		}
	}
	if dir == "" || os.MkdirAll(dir, 0755) != nil || explore(dir) != nil {
		return errors.New("无法打开保存目录，请检查目录是否存在")
	}
	return nil
}
func (s *service) api(w http.ResponseWriter, r *http.Request) {
	if r.Method != "POST" || s.token == "" || len(r.Header.Values("X-Session")) != 1 ||
		len(r.Header.Values("Origin")) != 1 || len(r.Header.Values("Content-Type")) != 1 ||
		r.Header.Get("X-Session") != s.token || r.Header.Get("Origin") != "http://"+s.host || r.Header.Get("Content-Type") != "application/json" {
		http.Error(w, "forbidden", 403)
		return
	}
	var request struct {
		Op, Text         string
		Key              int
		Keys             []int
		Refs             []string
		Compat, Reviewed bool
		Config           config
		Rows             [][]string
		Draft            draft
	}
	dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, 4<<20))
	if dec.Decode(&request) != nil || dec.Decode(&struct{}{}) != io.EOF {
		http.Error(w, "bad request", 400)
		return
	}
	var err error
	count := 0
	var report *retryReport
	s.mark()
	switch request.Op {
	case "draftInfo", "saveDraft", "loadDraft", "deleteDraft":
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(s.draftOp(request.Op, request.Draft))
		return
	case "checkCache":
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(s.q.checkCache(r.Context(), request.Key))
		return
	case "probe":
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(s.q.probe(r.Context(), request.Text, request.Compat))
		return
	case "xlsx", "csv":
		w.Header().Set("Content-Type", "application/octet-stream")
		if request.Op == "xlsx" {
			w.Write(xlsx(request.Rows))
		} else {
			w.Write(csvBytes(request.Rows))
		}
		return
	case "webList", "webLater", "webLogin", "webVerify", "webEnd", "webSearch", "webSpace", "webRead", "webNext", "webState":
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(web.action(r.Context(), request.Op, request.Text))
		return
	case "browsers", "setBrowser":
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(s.browserSettings(request.Op == "setBrowser", request.Text, browserPaths()))
		return
	case "locateHistory", "applyLocations":
		w.Header().Set("Content-Type", "application/json")
		if request.Op == "locateHistory" {
			json.NewEncoder(w).Encode(s.previewLocations(r.Context(), request.Refs))
		} else {
			json.NewEncoder(w).Encode(s.applyLocations(r.Context(), request.Text, request.Refs))
		}
		return
	case "checkHistory", "verifyHistory", "enrollHistory", "repairHistory", "openHistory":
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(s.q.historyAction(r.Context(), request.Op, request.Refs))
		return
	case "config", "configure", "history", "forget":
		s.q.mu.Lock()
		if request.Op == "configure" {
			if !request.Config.valid() {
				err = errors.New("请至少选择一种输出，并检查数值范围")
			} else {
				s.q.cfg = request.Config
				s.q.save()
				s.q.notify()
			}
		}
		if request.Op == "forget" {
			s.q.history = nil
			s.q.save()
		}
		response := dict{"Config": s.q.cfg, "FFmpeg": ffmpeg() != "", "Warning": s.q.warning}
		if request.Op == "history" {
			response["History"] = append([]record(nil), s.q.history...)
		}
		if err != nil {
			response["Error"] = err.Error()
		}
		s.q.mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(response)
		return
	case "status":
		if s.ready.CompareAndSwap(false, true) {
			signalReady()
		}
	case "plan":
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(planBatch(request.Text))
		return
	case "retryOriginal":
		stats, e := s.q.retryOriginal(request.Key, request.Text)
		report = &stats
		count = stats.Queued
		err = e
	case "retryFailed", "retrySelected":
		var stats retryReport
		if request.Op == "retrySelected" {
			stats, err = s.q.retrySelected(request.Keys)
		} else {
			stats = s.q.retryIssues(nil)
		}
		report = &stats
		count = stats.Queued
	case "inspect":
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(inspectMixed(r.Context(), request.Text))
		return
	case "checkExisting":
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(s.q.checkExisting(request.Text, request.Compat))
		return
	case "add":
		if request.Reviewed {
			var in []input
			in, err = checkedKeys(request.Text, batchLimit)
			if err == nil {
				count, err = s.q.enqueue(in, request.Compat, true)
			}
		} else {
			count, err = s.q.add(request.Text, request.Compat)
		}
	case "pick":
		err = s.chooseDir()
	case "open":
		err = s.openDir(request.Key)
	case "clearDone", "clear", "retry", "cancel", "pause", "resume", "pauseAll", "resumeAll":
		err = s.q.change(request.Op, request.Key, request.Compat)
	case "close":
		s.closing.Store(true)
	default:
		err = errors.New("未识别的操作")
	}
	result := s.q.snapshot()
	result.Added = count
	result.Retry = report
	if err != nil {
		result.Error = err.Error()
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	json.NewEncoder(w).Encode(result)
}
func (s *service) handler() http.Handler {
	assets, _ := fs.Sub(ui, "ui")
	web := http.FileServer(http.FS(assets))
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != s.host {
			http.Error(w, "forbidden", 403)
			return
		}
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Referrer-Policy", "no-referrer")
		w.Header().Set("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data: https://*.hdslb.com https://*.biliimg.com")
		if r.URL.Path == "/api" {
			s.api(w, r)
			return
		}
		if r.Method != "GET" && r.Method != "HEAD" {
			http.Error(w, "method", 405)
			return
		}
		// Avoid platform-specific .js associations overriding the embedded UI's MIME type.
		switch r.URL.Path {
		case "/app.js", "/studio.js", "/issues.js", "/history.js", "/relocate.js", "/cache.js":
			w.Header().Set("Content-Type", "text/javascript; charset=utf-8")
		case "/style.css":
			w.Header().Set("Content-Type", "text/css; charset=utf-8")
		case "/logo.svg":
			w.Header().Set("Content-Type", "image/svg+xml")
		case "/":
			w.Header().Set("Content-Type", "text/html; charset=utf-8")
		}
		if r.URL.Path == "/app.js" && managed() {
			script, _ := ui.ReadFile("ui/app.js")
			fmt.Fprintf(w, "'use strict';document.documentElement.dataset.hostTheme=%q;\n", os.Getenv("OMNORA_THEME"))
			w.Write(script)
			if probing() {
				fmt.Fprint(w, "\nconst probeTimer=setInterval(()=>{if(ready&&!jobs.some(busy)){clearInterval(probeTimer);setTimeout(()=>$('quitApp').click(),1800)}},250);")
			}
			return
		}
		web.ServeHTTP(w, r)
	})
}
func launch(exe, addr string) (bool, error) {
	if exe != "" {
		cmd := exec.Command(exe, "--app="+addr, "--window-size=1040,820", "--no-first-run", "--no-default-browser-check")
		if probing() {
			cmd.Args = append(cmd.Args, "--user-data-dir="+filepath.Join(os.Getenv("APPDATA"), "EdgeProbe"), "--disable-background-networking", "--disable-sync", "--disable-extensions")
		}
		if e := cmd.Start(); e == nil {
			go cmd.Wait()
			return true, nil
		}
	}
	if managed() {
		return false, errors.New("没有可用的浏览器")
	}
	if runtime.GOOS == "windows" {
		return false, exec.Command(filepath.Join(os.Getenv("SystemRoot"), "explorer.exe"), addr).Start()
	}
	return false, exec.Command("xdg-open", addr).Start()
}

var failureCode = 15

func managed() bool { return os.Getenv("OMNORA_SHIGUANG") == "1" }
func probing() bool { return managed() && os.Getenv("OMNORA_UI_PROBE") == "1" }

func runApp() (runErr error) {
	release, e := instance()
	if e != nil {
		return e
	}
	defer release()
	defer web.shutdown()
	failureCode = 11
	ln, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		return errors.New("无法在本机启动界面，请检查本地网络权限")
	}
	defer ln.Close()
	dir, config, pref := settings()
	chosen := resolveBrowser(pref, browserPaths())
	if managed() && chosen.path == "" {
		failureCode = 12
		return errors.New("未检测到支持的浏览器")
	}
	web.preferred.Store(pref)
	q := newQueue(dir, chosen.path)
	q.restore(config)
	var key [32]byte
	if _, e := rand.Read(key[:]); e != nil {
		return e
	}
	s := &service{q: q, preferred: pref, initial: chosen.ID, host: ln.Addr().String(), token: hex.EncodeToString(key[:]), config: config}
	s.mark()
	srv := &http.Server{Handler: s.handler(), ReadHeaderTimeout: 4 * time.Second, ReadTimeout: 10 * time.Second, IdleTimeout: 1 * time.Minute, MaxHeaderBytes: 16384}
	defer srv.Close()
	ctx, cancel := context.WithCancel(context.Background())
	finished := make(chan struct{})
	go func() { defer close(finished); q.worker(ctx) }()
	defer func() { cancel(); <-finished }()
	stopped := make(chan error, 1)
	go func() { stopped <- srv.Serve(ln) }()
	addr := "http://" + s.host + "/#" + s.token
	failureCode = 12
	if runtime.GOOS == "linux" && strings.TrimSpace(os.Getenv("BILIGLOW_DEV")) == "1" {
		fmt.Println(addr)
	} else if probing() && runtime.GOOS == "windows" {
		stop, err := startProbeBrowser(q.exe, addr)
		if err != nil {
			return errors.New("无法启动受管的浏览器自检")
		}
		defer func() {
			if err := stop(); err != nil && runErr == nil {
				runErr = errors.New("未能确认浏览器自检进程已全部退出")
			}
		}()
	} else if launched, err := launch(q.exe, addr); err != nil {
		return errors.New("无法打开界面，请安装 Microsoft Edge 或 Chrome 后重试")
	} else if !launched {
		s.q.mu.Lock()
		s.initial = ""
		s.q.mu.Unlock()
	}
	failureCode = 14
	ticker := time.NewTicker(time.Second)
	defer ticker.Stop()
	for {
		select {
		case err := <-stopped:
			return err
		case <-ticker.C:
			age := time.Now().Unix() - s.touched.Load()
			if managed() && !s.ready.Load() && age >= 60 {
				failureCode = 13
				return errors.New("界面连接超时")
			}
			if s.picking.Load() {
				continue
			}
			if s.closing.Load() && age >= 4 {
				return nil
			}
			if age > 180 {
				busy := false
				for _, t := range q.snapshot().Jobs {
					if active(t.State) {
						busy = true
						break
					}
				}
				if !busy || age > 900 {
					return nil
				}
			}
		}
	}
}
func main() {
	if len(os.Args) > 1 && strings.HasPrefix(os.Args[1], "--") {
		browser := ""
		if os.Args[1] == "--session" || os.Args[1] == "--download" {
			_, _, pref := settings()
			browser = resolveBrowser(pref, browserPaths()).path
		}
		douyin.RunIPC(browser)
		return
	}
	if e := runApp(); e != nil {
		if managed() {
			os.Exit(failureCode)
		}
		alert(e.Error())
	}
}
