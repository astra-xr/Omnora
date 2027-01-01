package main

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"encoding/base64"
	"encoding/hex"
	"fmt"
	"github.com/skip2/go-qrcode"
	"io"
	"math/big"
	"mime"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode"
)

type entry struct {
	ID, Name, From, Hash, Relative string
	Size                           int64
	path                           string
}
type part struct {
	clientRequest string
	manifest      string
	entry
	offset               int64
	completed, cancelled bool
	lock                 sync.Mutex
}
type pair struct {
	Code, IP string
	key      string
}

var mu sync.Mutex
var lan *http.Server
var changing sync.Mutex
var info = map[string]string{}
var pending, active pair
var denied string
var pairExpires, pairWindow time.Time
var pairIssued, invalidApprovals int

// Guarded by mu. Polling an existing challenge never extends its lifetime.
func expirePairLocked(now time.Time) {
	if pending.key != "" && !now.Before(pairExpires) {
		pending = pair{}
	}
}

var files = []entry{}
var parts = map[string]*part{}
var inbox, cache, message, invite string
var ips = []string{}
var allowedPeer = func(ip net.IP) bool { return ip.IsPrivate() }

func initApp(m *http.ServeMux) {
	home, _ := os.UserHomeDir()
	inbox = filepath.Join(home, "Downloads", "Feidu")
	var err error
	cache, err = os.MkdirTemp("", "Feidu-")
	if err != nil {
		panic(err)
	}
	addrs, _ := net.InterfaceAddrs()
	for _, a := range addrs {
		if i, ok := a.(*net.IPNet); ok && i.IP.To4() != nil && i.IP.IsPrivate() {
			ips = append(ips, i.IP.String())
		}
	}
	m.HandleFunc("POST /api/open", func(w http.ResponseWriter, r *http.Request) {
		if err := os.MkdirAll(inbox, 0700); err != nil {
			fail(w, err.Error())
			return
		}
		exec.Command("explorer.exe", inbox).Start()
		send(w, true)
	})
	m.HandleFunc("POST /api/share", start)
	m.HandleFunc("POST /api/extend", extendShare)
	m.HandleFunc("POST /api/stop", func(w http.ResponseWriter, r *http.Request) { stop(); send(w, true) })
	m.HandleFunc("POST /api/approve", func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		defer mu.Unlock()
		expirePairLocked(time.Now())
		if expiredLocked() || pending.key == "" || pending.Code != r.URL.Query().Get("code") {
			if pending.key != "" {
				invalidApprovals++
				if invalidApprovals >= 5 {
					pending = pair{}
				}
			}
			fail(w, "配对已过期")
			return
		}
		if r.URL.Query().Get("allow") == "yes" {
			active = pending
		} else {
			denied = pending.key
		}
		pending = pair{}
		send(w, true)
	})
	routes(m, false)
}
func stop() { stopSession("") }
func stopSession(expected string) {
	changing.Lock()
	defer changing.Unlock()
	mu.Lock()
	if expected != "" {
		if expected != invite || deadline.IsZero() {
			mu.Unlock()
			return
		}
		if !expiredLocked() {
			scheduleLocked(deadline)
			mu.Unlock()
			return
		}
	}
	timedOut = expected != ""
	scheduleLocked(time.Time{})
	s := lan
	lan = nil
	info = map[string]string{}
	active = pair{}
	pending = pair{}
	invite = ""
	pairExpires, pairWindow = time.Time{}, time.Time{}
	pairIssued, invalidApprovals = 0, 0
	denied = ""
	message = ""
	var stale []*part
	for _, p := range parts {
		if p.From == "设备" {
			stale = append(stale, p)
		}
	}
	mu.Unlock()
	if s != nil {
		s.Close()
	}
	for _, p := range stale {
		discard(p)
	}
	mu.Lock()
	keep := make([]entry, 0, len(files))
	for _, f := range files {
		if f.From == "电脑" {
			keep = append(keep, f)
		}
	}
	files = keep
	mu.Unlock()
}
func shutdownApp() { stop(); os.RemoveAll(cache) }
func start(w http.ResponseWriter, r *http.Request) {
	changing.Lock()
	defer changing.Unlock()
	mode, limit, err := accessMode(r.URL.Query().Get("mode"), r.URL.Query().Get("quota"))
	if err != nil {
		fail(w, err.Error())
		return
	}
	duration, err := shareLimit(r.URL.Query().Get("minutes"))
	if err != nil {
		fail(w, err.Error())
		return
	}
	ip := r.URL.Query().Get("ip")
	allowed := false
	for _, v := range ips {
		if v == ip {
			allowed = true
		}
	}
	if !allowed {
		fail(w, "没有找到该局域网地址")
		return
	}
	mu.Lock()
	defer mu.Unlock()
	if lan != nil {
		fail(w, "请先停止上次分享")
		return
	}
	priv, e := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if e != nil {
		fail(w, e.Error())
		return
	}
	cert := &x509.Certificate{SerialNumber: big.NewInt(time.Now().UnixNano()), IPAddresses: []net.IP{net.ParseIP(ip)}, NotBefore: time.Now().Add(-time.Hour), NotAfter: time.Now().Add(24 * time.Hour), KeyUsage: x509.KeyUsageDigitalSignature, ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth}}
	der, e := x509.CreateCertificate(rand.Reader, cert, cert, &priv.PublicKey, priv)
	if e != nil {
		fail(w, e.Error())
		return
	}
	l, e := net.Listen("tcp4", ip+":0")
	if e != nil {
		fail(w, e.Error())
		return
	}
	addr := l.Addr().String()
	invite = secret()
	nonce := invite
	receipts = inboxStats{Limit: limit}
	url := "https://" + addr + "/#" + nonce
	png, _ := qrcode.Encode(url, qrcode.Medium, 280)
	info = map[string]string{"url": url, "qr": base64.StdEncoding.EncodeToString(png), "fp": fmt.Sprintf("%X", sha256.Sum256(der))}
	info["mode"] = mode
	g := http.NewServeMux()
	routes(g, true)
	h := site(addr, g, func(r *http.Request) bool {
		mu.Lock()
		defer mu.Unlock()
		remote, _, _ := net.SplitHostPort(r.RemoteAddr)
		if expiredLocked() || !allowedPeer(net.ParseIP(remote)) || invite != nonce || r.Header.Get("X-Session") != nonce {
			return false
		}
		if !allowGuest(r.URL.Path, mode) {
			return false
		}
		if r.URL.Path == "/api/pair" {
			return true
		}
		return active.key != "" && active.key == r.Header.Get("X-Device")
	}, true)
	s := server(h)
	lan = s
	timedOut = false
	if duration > 0 {
		scheduleLocked(time.Now().Add(duration))
	}
	go s.Serve(tls.NewListener(l, &tls.Config{Certificates: []tls.Certificate{{Certificate: [][]byte{der}, PrivateKey: priv}}, MinVersion: tls.VersionTLS12}))
	send(w, true)
}
func clean(name string) string {
	name = filepath.Base(strings.ReplaceAll(name, "\\", "/"))
	name = strings.Map(func(c rune) rune {
		if unicode.IsControl(c) || unicode.Is(unicode.Cf, c) || strings.ContainsRune("<>:\"/\\|?*", c) {
			return '_'
		}
		return c
	}, name)
	name = strings.Trim(name, " .")
	if name == "" {
		return "file"
	}
	if len([]rune(name)) > 100 {
		name = strings.TrimRight(string([]rune(name)[:100]), " .")
	}
	// Protect the same ZIP component names on every build host.
	base, _, _ := strings.Cut(name, ".")
	base = strings.ToUpper(strings.TrimRight(base, " "))
	switch base {
	case "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$":
		return "_" + name
	}
	if (strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT")) && len([]rune(base)) == 4 && strings.ContainsRune("123456789¹²³", []rune(base)[3]) {
		return "_" + name
	}
	return name
}
func routes(m *http.ServeMux, guest bool) {
	side := "电脑"
	if guest {
		side = "设备"
	}
	if guest {
		m.HandleFunc("POST /api/pair", func(w http.ResponseWriter, r *http.Request) {
			mu.Lock()
			defer mu.Unlock()
			if invite == "" || expiredLocked() || r.Header.Get("X-Session") != invite {
				fail(w, "分享已停止")
				return
			}
			k := r.Header.Get("X-Device")
			if _, err := hex.DecodeString(k); len(k) != 48 || err != nil {
				fail(w, "无效的设备标识")
				return
			}
			now := time.Now()
			expirePairLocked(now)
			if denied == k {
				send(w, "denied")
				return
			}
			if active.key == k {
				send(w, "ok")
				return
			}
			if active.key != "" || pending.key != "" && pending.key != k {
				send(w, "busy")
				return
			}
			if pending.key == "" {
				ip, _, _ := net.SplitHostPort(r.RemoteAddr)
				if !now.Before(pairWindow) {
					pairWindow = now.Add(time.Minute)
					pairIssued = 0
				}
				if pairIssued >= 6 {
					http.Error(w, "配对请求过多，请稍后重试", http.StatusTooManyRequests)
					return
				}
				n, err := rand.Int(rand.Reader, big.NewInt(1000000))
				if err != nil {
					fail(w, "无法生成配对码")
					return
				}
				pairIssued++
				invalidApprovals = 0
				pairExpires = now.Add(2 * time.Minute)
				pending = pair{fmt.Sprintf("%06d", n), ip, k}
			}
			send(w, pending.Code)
		})
	}
	m.HandleFunc("POST /api/unfinished", resumeList(side))
	m.HandleFunc("POST /api/preview", preview)
	m.HandleFunc("POST /api/list", func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		if guest && (expiredLocked() || invite == "" || r.Header.Get("X-Session") != invite) {
			mu.Unlock()
			fail(w, "分享已停止")
			return
		}
		mode := info["mode"]
		visible, text := visibleShare(guest, mode, files, message)
		d := map[string]any{"remaining": remainingLocked(), "files": visible, "text": text, "readOnly": mode == "readonly", "inboxOnly": mode == "inbox"}
		if mode == "inbox" {
			d["receipt"] = receipts
			d["reserved"] = receipts.reserved(parts)
		}
		if !guest {
			d["timedOut"] = timedOut
			d["lan"] = info
			d["ips"] = ips
			expirePairLocked(time.Now())
			d["pending"] = pending
			d["peer"] = active.IP
			d["inbox"] = inbox
		}
		mu.Unlock()
		send(w, d)
	})
	m.HandleFunc("POST /api/text", func(w http.ResponseWriter, r *http.Request) {
		var v string
		if !decode(w, r, &v) {
			return
		}
		mu.Lock()
		defer mu.Unlock()
		if guest && (expiredLocked() || r.Header.Get("X-Session") != invite) {
			fail(w, "分享已停止")
			return
		}
		message = v
		send(w, true)
	})
	m.HandleFunc("POST /api/new", func(w http.ResponseWriter, r *http.Request) {
		var a struct {
			Name, Resume, Relative, Manifest, Request string
			Size                                      int64
		}
		if !decode(w, r, &a) {
			return
		}
		if !validManifest(a.Manifest) {
			fail(w, "文件指纹格式无效")
			return
		}
		if a.Size < 0 || a.Size > 1<<40 {
			fail(w, "单文件不能超过 1 TB")
			return
		}
		mu.Lock()
		if guest && (expiredLocked() || r.Header.Get("X-Session") != invite) {
			mu.Unlock()
			fail(w, "分享已停止")
			return
		}
		if len(a.Request) > 80 {
			mu.Unlock()
			fail(w, "无效的请求编号")
			return
		}
		if a.Resume == "" && a.Request != "" {
			for _, candidate := range parts {
				if candidate.From == side && candidate.clientRequest == a.Request {
					a.Resume = candidate.ID
					break
				}
			}
		}
		p := parts[a.Resume]
		if a.Resume != "" {
			if p == nil {
				for _, f := range files {
					if f.ID == a.Resume && f.From == side && f.Name == clean(a.Name) && f.Size == a.Size {
						mu.Unlock()
						send(w, map[string]any{"id": f.ID, "offset": f.Size, "done": true})
						return
					}
				}
			}
			if p != nil && p.From == side && p.manifest != a.Manifest {
				mu.Unlock()
				fail(w, "文件内容与原任务不一致，已保留进度，请重新选择原文件")
				return
			}
			if p == nil || p.From != side || p.Name != clean(a.Name) || p.Size != a.Size {
				mu.Unlock()
				fail(w, "任务不存在或与原文件不匹配，请重新选择文件")
				return
			}
		} else {
			if guest && info["mode"] == "inbox" && !receipts.canAccept(a.Size, parts) {
				mu.Unlock()
				fail(w, "本次接收额度不足，请取消待传任务或联系电脑端重新开启分享")
				return
			}
			if len(parts) >= 1024 {
				mu.Unlock()
				fail(w, "未完成的传输过多，请重启")
				return
			}
			id := secret()
			p = &part{clientRequest: a.Request, manifest: a.Manifest, entry: entry{ID: id, Name: clean(a.Name), Relative: zipPath(a.Relative, clean(a.Name)), From: side, Size: a.Size, path: filepath.Join(cache, id)}}
			parts[id] = p
		}
		mu.Unlock()
		p.lock.Lock()
		defer p.lock.Unlock()
		send(w, map[string]any{"id": p.ID, "offset": p.offset, "done": p.completed})
	})
	m.HandleFunc("POST /api/chunk", func(w http.ResponseWriter, r *http.Request) {
		q := r.URL.Query()
		mu.Lock()
		p := parts[q.Get("id")]
		mu.Unlock()
		if p == nil || p.From != side {
			fail(w, "任务已失效")
			return
		}
		p.lock.Lock()
		defer p.lock.Unlock()
		if p.completed || p.cancelled {
			fail(w, "该文件已完成")
			return
		}
		off, err := strconv.ParseInt(q.Get("offset"), 10, 64)
		if err != nil || off != p.offset || r.ContentLength < 0 || r.ContentLength > 4<<20 || off+r.ContentLength > p.Size {
			fail(w, "分块位置或大小错误，请重试")
			return
		}
		data, e := io.ReadAll(http.MaxBytesReader(w, r.Body, 4<<20))
		if e != nil || int64(len(data)) != r.ContentLength {
			fail(w, "分块接收不完整")
			return
		}
		f, e := os.OpenFile(p.path, os.O_CREATE|os.O_RDWR, 0600)
		if e != nil {
			fail(w, e.Error())
			return
		}
		defer f.Close()
		if _, e = f.WriteAt(data, off); e != nil {
			fail(w, "写入失败，请检查磁盘空间")
			return
		}
		p.offset += int64(len(data))
		if p.offset == p.Size {
			if e = f.Truncate(p.Size); e != nil {
				fail(w, "临时文件无法调整大小")
				return
			}
			if _, e = f.Seek(0, io.SeekStart); e != nil {
				fail(w, "临时文件无法读取")
				return
			}
			sum, proof, err := fileDigests(f, p.manifest != "")
			if err != nil {
				fail(w, "无法核验文件")
				return
			}
			if p.manifest != "" && proof != p.manifest {
				p.offset = 0
				f.Truncate(0)
				fail(w, "文件校验失败，请重新传输，未发布残缺文件")
				return
			}
			p.Hash = sum
			f.Close()
			if guest {
				if e = os.MkdirAll(inbox, 0700); e != nil {
					fail(w, "无法创建接收目录")
					return
				}
				target := filepath.Join(inbox, p.ID[:12]+"_"+p.Name)
				if e = os.Link(p.path, target); e != nil {
					src, e := os.Open(p.path)
					if e != nil {
						fail(w, "临时文件读取失败")
						return
					}
					defer src.Close()
					dest, e := os.OpenFile(target, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
					if e != nil {
						fail(w, "接收目录不可写")
						return
					}
					_, e = io.Copy(dest, src)
					closing := dest.Close()
					if e != nil || closing != nil {
						os.Remove(target)
						fail(w, "保存失败，请检查空间")
						return
					}
				}
				os.Remove(p.path)
				p.path = target
			}
			p.completed = true
			mu.Lock()
			if guest && info["mode"] == "inbox" {
				receipts.Received += p.Size
				receipts.Count++
			}
			files = append(files, p.entry)
			delete(parts, p.ID)
			mu.Unlock()
		}
		send(w, p.offset)
	})
	m.HandleFunc("POST /api/remove", func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		defer mu.Unlock()
		for i, f := range files {
			if f.ID == r.URL.Query().Get("id") && (!guest || f.From == side) {
				if f.From == "电脑" {
					if e := os.Remove(f.path); e != nil && !os.IsNotExist(e) {
						fail(w, "文件正在使用，请稍后撤回")
						return
					}
				}
				files = append(files[:i], files[i+1:]...)
				break
			}
		}
		send(w, true)
	})
	m.HandleFunc("POST /api/cancel", func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		p := parts[r.URL.Query().Get("id")]
		mu.Unlock()
		if p != nil && p.From == side {
			discard(p)
		}
		send(w, true)
	})
	m.HandleFunc("POST /api/get", func(w http.ResponseWriter, r *http.Request) {
		if id := r.URL.Query().Get("id"); id == "all" || id == "picked" {
			bundle(w, r)
			return
		}
		mu.Lock()
		var item entry
		for _, f := range files {
			if f.ID == r.URL.Query().Get("id") {
				item = f
				break
			}
		}
		mu.Unlock()
		if item.ID == "" {
			fail(w, "分享已撤回")
			return
		}
		f, e := os.Open(item.path)
		if e != nil {
			fail(w, "文件已移走")
			return
		}
		defer f.Close()
		w.Header().Set("Content-Type", "application/octet-stream")
		w.Header().Set("Content-Disposition", mime.FormatMediaType("attachment", map[string]string{"filename": item.Name}))
		http.ServeContent(w, r, "file", time.Time{}, f)
	})
}
