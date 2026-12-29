package main

import (
	"archive/zip"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"html"
	"io"
	"mime"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
)

type zipState struct{ Done, Total, Failed int }

var packs = struct {
	sync.Mutex
	tasks map[string]zipState
}{tasks: map[string]zipState{}}

func zipStatus(w http.ResponseWriter, r *http.Request) {
	packs.Lock()
	s := packs.tasks[r.URL.Query().Get("id")]
	packs.Unlock()
	send(w, s)
}
func shutdownApp() {}
func initApp(m *http.ServeMux) {
	m.HandleFunc("POST /api/workbook", workbook)
	m.HandleFunc("POST /api/read", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			URL, HTML, Selector string
			Fields              []field
		}
		if json.NewDecoder(http.MaxBytesReader(w, r.Body, 16<<20)).Decode(&req) != nil {
			fail(w, "请输入网址或导入小于 12 MB 的 HTML")
			return
		}
		if req.HTML == "" {
			var e error
			req.HTML, req.URL, e = pageBody(r.Context(), req.URL)
			if e != nil {
				fail(w, e.Error())
				return
			}
		}
		result, e := parseFields(req.HTML, req.URL, req.Selector, req.Fields)
		if e != nil {
			fail(w, e.Error())
			return
		}
		send(w, result)
	})
	m.HandleFunc("POST /api/preview", func(w http.ResponseWriter, r *http.Request) {
		var u string
		if !decode(w, r, &u) {
			return
		}
		b, _, _, e := fetch(r.Context(), u, 8<<20)
		if e != nil {
			fail(w, e.Error())
			return
		}
		t := http.DetectContentType(b)
		if !strings.HasPrefix(t, "image/") {
			fail(w, "无法预览该图片格式")
			return
		}
		w.Header().Set("Content-Type", t)
		w.Write(b)
	})
	m.HandleFunc("POST /api/zip", archive)
	m.HandleFunc("POST /api/zipStatus", zipStatus)
	m.HandleFunc("POST /api/batch", batch)
}
func archive(w http.ResponseWriter, r *http.Request) {
	var doc result
	if json.NewDecoder(http.MaxBytesReader(w, r.Body, 24<<20)).Decode(&doc) != nil || len(doc.Items) > 100 {
		fail(w, "单次最多 100 项，正文与清单合计不超过 24 MB")
		return
	}
	id := r.URL.Query().Get("id")
	update := func(n, bad int) {
		if id != "" {
			packs.Lock()
			packs.tasks[id] = zipState{n, len(doc.Items), bad}
			packs.Unlock()
		}
	}
	update(0, 0)
	defer func() { packs.Lock(); delete(packs.tasks, id); packs.Unlock() }()
	tmp, e := os.MkdirTemp("", "Zhaixing-")
	if e != nil {
		fail(w, "无法创建打包临时目录")
		return
	}
	defer os.RemoveAll(tmp)
	buf, e := os.CreateTemp(tmp, "pack-")
	if e != nil {
		fail(w, "无法创建离线包")
		return
	}
	defer buf.Close()
	page, e := os.CreateTemp(tmp, "page-")
	if e != nil {
		fail(w, "无法保存阅读版")
		return
	}
	defer page.Close()
	z := zip.NewWriter(buf)
	var problem error
	put := func(name string, b []byte) {
		if problem != nil {
			return
		}
		f, e := z.Create(name)
		if e != nil {
			problem = e
			return
		}
		_, problem = f.Write(b)
	}
	writePage := func(t string) {
		if problem == nil {
			_, problem = page.WriteString(t)
		}
	}

	put("article.md", []byte(doc.Markdown))
	put("article.txt", []byte(doc.Text))
	manifest, _ := json.MarshalIndent(doc.Items, "", "  ")
	put("resources.json", manifest)
	var log strings.Builder
	var failed []string
	esc := html.EscapeString
	writePage(`<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'"><title>` + esc(doc.Title) + `</title><style>body{font:17px/1.9 system-ui;max-width:780px;margin:5% auto;padding:24px;overflow-wrap:anywhere}article{white-space:pre-wrap}img{max-width:100%}small{color:#687586}</style><h1>` + esc(doc.Title) + "</h1><small>" + esc(doc.URL) + "</small><article>" + esc(doc.Text) + "</article>")
	var total int
	for i, it := range doc.Items {
		update(i, len(failed))
		if problem != nil {
			break
		}
		if r.Context().Err() != nil {
			return
		}
		if total >= 96<<20 {
			fmt.Fprintln(&log, i+1, it.URL, "总资源达到 96 MB，未处理")
			failed = append(failed, strconv.Itoa(i))
			continue
		}
		b, _, ct, e := fetch(r.Context(), it.URL, 24<<20)
		if e != nil {
			failed = append(failed, strconv.Itoa(i))
			fmt.Fprintln(&log, i+1, it.URL, e)
			continue
		}
		if total+len(b) > 96<<20 {
			failed = append(failed, strconv.Itoa(i))
			fmt.Fprintln(&log, i+1, it.URL, "超出总大小限制")
			continue
		}
		total += len(b)
		t := http.DetectContentType(b)
		ext := map[string]string{"image/png": "png", "image/gif": "gif", "image/webp": "webp", "image/jpeg": "jpg", "image/bmp": "bmp", "application/pdf": "pdf", "application/zip": "zip", "video/mp4": "mp4", "audio/mpeg": "mp3", "video/webm": "webm"}[t]
		if ext == "" {
			typ, _, _ := mime.ParseMediaType(ct)
			ext = map[string]string{"text/css": "css.txt", "font/woff2": "woff2", "font/woff": "woff", "text/plain": "txt", "text/html": "html.txt", "application/json": "json", "image/avif": "avif"}[typ]
		}
		if ext == "" {
			ext = "bin"
		}
		name := fmt.Sprintf("assets/%03d.%s", i+1, ext)
		put(name, b)
		fmt.Fprintln(&log, name, it.URL)
		if strings.HasPrefix(t, "image/") {
			writePage("<figure><img src=\"data:" + t + ";base64,")
			if problem == nil {
				enc := base64.NewEncoder(base64.StdEncoding, page)
				_, problem = enc.Write(b)
				if closeErr := enc.Close(); problem == nil {
					problem = closeErr
				}
			}
			writePage("\"><figcaption>" + esc(it.Name) + "</figcaption></figure>")
		}
	}
	update(len(doc.Items), len(failed))
	writePage("</html>")
	if problem == nil {
		if _, problem = page.Seek(0, 0); problem == nil {
			var target io.Writer
			target, problem = z.Create("index.html")
			if problem == nil {
				_, problem = io.Copy(target, page)
			}
		}
	}
	put("report.txt", []byte(log.String()))
	if e := z.Close(); e != nil || problem != nil {
		fail(w, "离线包写入失败，请检查临时磁盘的剩余空间")
		return
	}
	n, e := buf.Seek(0, io.SeekEnd)
	if e != nil {
		fail(w, "无法读取打包结果")
		return
	}
	if _, e = buf.Seek(0, 0); e != nil {
		fail(w, "无法读取离线包")
		return
	}
	w.Header().Set("Content-Type", "application/zip")
	w.Header().Set("Content-Length", strconv.FormatInt(n, 10))
	w.Header().Set("X-Failed-Items", strings.Join(failed, ","))
	io.Copy(w, buf)
}

func batch(w http.ResponseWriter, r *http.Request) {
	var docs []result
	if json.NewDecoder(http.MaxBytesReader(w, r.Body, 48<<20)).Decode(&docs) != nil || len(docs) == 0 || len(docs) > 30 {
		fail(w, "合计最多 30 篇、48 MB，请减少本批文章")
		return
	}
	w.Header().Set("Content-Type", "application/zip")
	z := zip.NewWriter(w)
	defer z.Close()
	var titles strings.Builder
	for i, doc := range docs {
		fmt.Fprintf(&titles, "%02d  %s\n%s\n\n", i+1, doc.Title, doc.URL)
		for ext, body := range map[string]string{"md": doc.Markdown, "txt": doc.Text} {
			f, err := z.Create(fmt.Sprintf("%02d.%s", i+1, ext))
			if err != nil {
				return
			}
			if _, err = f.Write([]byte(body)); err != nil {
				return
			}
		}
	}
	f, err := z.Create("index.txt")
	if err == nil {
		f.Write([]byte(titles.String()))
	}
}
