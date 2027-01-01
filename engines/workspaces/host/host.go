// Package host owns only the local work window. The three modules own their
// API routes, data, permission prompts and shutdown hooks.
package host

import (
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"sync"
	"sync/atomic"
	"time"
)

//go:embed theme.css
var theme string

func Style(w http.ResponseWriter) {
	w.Header().Set("Content-Type", "text/css; charset=utf-8")
	fmt.Fprint(w, "section,.card{backdrop-filter:blur(16px);box-shadow:0 8px 24px #13295309} header{height:auto;min-height:82px;padding:12px 0} @media(prefers-reduced-motion:reduce){*{transition:none!important}}")
	if os.Getenv("OMNORA_THEME") == "dark" {
		fmt.Fprint(w, theme)
	}
}

func start(c *exec.Cmd) bool {
	if c.Start() != nil {
		return false
	}
	go c.Wait()
	return true
}
func openWindow(url string) bool {
	if runtime.GOOS != "windows" {
		return start(exec.Command("xdg-open", url))
	}
	for _, env := range []string{"ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"} {
		if base := os.Getenv(env); base != "" {
			path := filepath.Join(base, "Microsoft", "Edge", "Application", "msedge.exe")
			args := []string{"--app=" + url, "--window-size=1230,840", "--no-first-run"}
			if os.Getenv("OMNORA_UI_PROBE") == "1" {
				// Keep QA sessions and their browser history out of the user's profile.
				profile, err := os.MkdirTemp("", "omnora-browser-")
				if err != nil {
					return false
				}
				args = append(args, "--user-data-dir="+profile, "--no-default-browser-check", "--disable-background-networking")
				cmd := exec.Command(path, args...)
				if cmd.Start() != nil {
					os.Remove(profile)
					continue
				}
				go func() { cmd.Wait(); os.RemoveAll(profile) }()
				return true
			}
			if start(exec.Command(path, args...)) {
				return true
			}
		}
	}
	if os.Getenv("OMNORA_UI_PROBE") == "1" {
		return false
	}
	return start(exec.Command(filepath.Join(os.Getenv("SystemRoot"), "System32", "rundll32.exe"), "url.dll,FileProtocolHandler", url))
}

type Site func(string, http.Handler, func(*http.Request) bool, bool) http.Handler

func Run(name, key string, site Site, init func(*http.ServeMux), shutdown func(), server func(http.Handler) *http.Server) int {
	if len(os.Args) == 2 && os.Args[1] == "--version" {
		fmt.Println(name + " 0.9.0")
		return 0
	}
	release, code := acquire(name)
	if code != 0 {
		return code
	}
	defer release()
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		return 11
	}
	defer l.Close()
	addr := l.Addr().String()
	mux := http.NewServeMux()
	var beat atomic.Int64
	beat.Store(time.Now().UnixNano())
	reply := func(w http.ResponseWriter, b bool) {
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(b)
	}
	mux.HandleFunc("POST /api/leaving", func(w http.ResponseWriter, r *http.Request) {
		stamp := beat.Load()
		reply(w, true)
		time.AfterFunc(8*time.Second, func() {
			if beat.Load() == stamp {
				l.Close()
			}
		})
	})
	mux.HandleFunc("POST /api/ping", func(w http.ResponseWriter, r *http.Request) { reply(w, true) })
	mux.HandleFunc("POST /api/exit", func(w http.ResponseWriter, r *http.Request) {
		reply(w, true)
		time.AfterFunc(300*time.Millisecond, func() { l.Close() })
	})
	var ready sync.Once
	var connected atomic.Bool
	mux.HandleFunc("POST /api/ready", func(w http.ResponseWriter, r *http.Request) {
		ready.Do(func() { signalReady(); connected.Store(true) })
		reply(w, os.Getenv("OMNORA_UI_PROBE") == "1")
	})
	init(mux)
	defer shutdown()
	h := site(addr, mux, func(r *http.Request) bool {
		if name == "Lueying" && r.Method == http.MethodGet && r.URL.Path == "/api/record/play" {
			return true
		}
		if r.Header.Get("X-Session") != key {
			return false
		}
		beat.Store(time.Now().UnixNano())
		return true
	}, false)
	url := "http://" + addr + "/#" + key
	if os.Getenv("LOCAL_TEST") == "1" {
		fmt.Println(url)
	} else if !openWindow(url) {
		return 12
	}
	// Do not close a slow or busy window which already has authenticated traffic.
	first := beat.Load()
	var timeout atomic.Bool
	initial := time.AfterFunc(60*time.Second, func() {
		if !connected.Load() && beat.Load() == first {
			timeout.Store(true)
			l.Close()
		}
	})
	defer initial.Stop()
	done := make(chan struct{})
	defer close(done)
	go func() {
		tick := time.NewTicker(time.Minute)
		defer tick.Stop()
		for {
			select {
			case <-done:
				return
			case <-tick.C:
				if time.Now().UnixNano()-beat.Load() > int64(15*time.Minute) {
					l.Close()
					return
				}
			}
		}
	}()
	srv := server(h)
	defer srv.Close()
	err = srv.Serve(l)
	if timeout.Load() {
		return 13
	}
	if err != nil && !errors.Is(err, net.ErrClosed) && !errors.Is(err, http.ErrServerClosed) {
		return 14
	}
	return 0
}
