package main

import (
	"bytes"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"sync"
	"time"
)

type recording struct {
	id, partial, final string
	size               int64
	done               bool
	created            os.FileInfo
}

func (rec *recording) owns(path string, f *os.File) bool {
	info, err := os.Lstat(path)
	if err != nil || !info.Mode().IsRegular() || info.Size() != rec.size || !os.SameFile(rec.created, info) {
		return false
	}
	if f == nil {
		return true
	}
	current, err := f.Stat()
	return err == nil && current.Size() == rec.size && os.SameFile(rec.created, current)
}

type shelf struct {
	sync.Mutex
	folder string
	items  map[string]*recording
}

func registerRecords(m *http.ServeMux, folder string) {
	s := &shelf{folder: folder, items: make(map[string]*recording)}
	m.HandleFunc("POST /api/record/open", func(w http.ResponseWriter, r *http.Request) {
		if e := os.MkdirAll(folder, 0700); e != nil {
			fail(w, e.Error())
			return
		}
		if e := exec.Command("explorer.exe", folder).Start(); e != nil {
			fail(w, "请手动打开 "+folder)
			return
		}
		send(w, true)
	})
	m.HandleFunc("POST /api/record/start", func(w http.ResponseWriter, r *http.Request) {
		s.Lock()
		defer s.Unlock()
		if e := os.MkdirAll(folder, 0700); e != nil {
			fail(w, "录像目录不可写，请检查权限")
			return
		}
		id := secret()
		final := filepath.Join(folder, "掠影-"+time.Now().Format("20060102-150405")+"-"+id[:10]+".webm")
		rec := &recording{id: id, final: final, partial: final + ".part"}
		f, e := os.OpenFile(rec.partial, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if e != nil {
			fail(w, "无法创建录像文件，请检查磁盘和目录权限")
			return
		}
		rec.created, e = f.Stat()
		if f.Close() != nil || e != nil {
			fail(w, "无法确认录像文件身份")
			return
		}
		s.items[id] = rec
		send(w, map[string]string{"id": id, "path": final})
	})
	m.HandleFunc("POST /api/record/write", func(w http.ResponseWriter, r *http.Request) {
		b, e := io.ReadAll(http.MaxBytesReader(w, r.Body, 4<<20))
		if e != nil || len(b) == 0 {
			fail(w, "录像分块为空或超过 4 MiB")
			return
		}
		q := r.URL.Query()
		off, e := strconv.ParseInt(q.Get("offset"), 10, 64)
		s.Lock()
		defer s.Unlock()
		rec := s.items[q.Get("id")]
		if rec == nil || rec.done || e != nil || off < 0 || off > rec.size {
			fail(w, "录像任务或偏移无效")
			return
		}
		if off == 0 && !bytes.HasPrefix(b, []byte{0x1a, 0x45, 0xdf, 0xa3}) {
			fail(w, "当前浏览器没有输出 WebM")
			return
		}
		f, e := os.OpenFile(rec.partial, os.O_RDWR, 0600)
		if e != nil {
			fail(w, "录像临时文件已移走或不可写")
			return
		}
		defer f.Close()
		if !rec.owns(rec.partial, f) {
			fail(w, "录像临时文件已被替换或修改")
			return
		}
		if off < rec.size {
			prev := make([]byte, len(b))
			if off+int64(len(b)) != rec.size {
				fail(w, "录像分块次序异常")
				return
			}
			if _, e = f.ReadAt(prev, off); e != nil || !bytes.Equal(prev, b) {
				fail(w, "重复分块内容不一致")
				return
			}
			send(w, rec.size)
			return
		}
		if _, e = f.WriteAt(b, off); e != nil {
			f.Truncate(off)
			fail(w, "写入失败，请检查磁盘剩余空间")
			return
		}
		if e = f.Sync(); e != nil {
			f.Truncate(off)
			fail(w, "磁盘同步失败，已保留已写入部分")
			return
		}
		rec.size += int64(len(b))
		send(w, rec.size)
	})
	m.HandleFunc("POST /api/record/finish", func(w http.ResponseWriter, r *http.Request) {
		var a struct {
			ID         string
			Size       int64
			Incomplete bool
		}
		if !decode(w, r, &a) {
			return
		}
		s.Lock()
		defer s.Unlock()
		rec := s.items[a.ID]
		if rec == nil {
			fail(w, "找不到录制任务")
			return
		}
		if rec.done {
			if !rec.owns(rec.final, nil) {
				fail(w, "录像文件已移动或修改")
				return
			}
			send(w, rec.final)
			return
		}
		if !rec.owns(rec.partial, nil) {
			fail(w, "录像临时文件已被替换或修改")
			return
		}
		if rec.size == 0 {
			os.Remove(rec.partial)
			delete(s.items, a.ID)
			fail(w, "未收到录像内容")
			return
		}
		if a.Incomplete || a.Size != rec.size {
			fail(w, "录像不完整，已保留临时文件 "+rec.partial)
			return
		}
		if _, e := os.Lstat(rec.final); !os.IsNotExist(e) {
			fail(w, "目标文件已存在，保留临时文件 "+rec.partial)
			return
		}
		if e := os.Rename(rec.partial, rec.final); e != nil {
			fail(w, fmt.Sprintf("无法完成保存，临时文件 %s", rec.partial))
			return
		}
		rec.done = true
		send(w, rec.final)
	})
	// Random per-recording capability for the local video element's Range requests.
	m.HandleFunc("GET /api/record/play", func(w http.ResponseWriter, r *http.Request) {
		s.Lock()
		rec := s.items[r.URL.Query().Get("id")]
		name := ""
		if rec != nil && rec.done {
			name = rec.final
		}
		s.Unlock()
		if name == "" {
			http.NotFound(w, r)
			return
		}
		f, e := os.Open(name)
		if e != nil {
			http.NotFound(w, r)
			return
		}
		defer f.Close()
		if !rec.owns(name, f) {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "video/webm")
		w.Header().Set("Cross-Origin-Resource-Policy", "same-origin")
		http.ServeContent(w, r, "record.webm", time.Time{}, f)
	})
}
