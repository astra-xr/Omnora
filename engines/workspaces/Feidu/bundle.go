package main

import (
	"archive/zip"
	"crypto/sha256"
	"fmt"
	"io"
	"net/http"
	"os"
	"path"
	"strings"
)

// Folder paths are used only inside ZIP entries. Never join a peer path to disk.
func zipPath(relative, name string) string {
	dirs := strings.Split(strings.ReplaceAll(relative, "\\", "/"), "/")
	if len(dirs) > 16 || len(relative) > 600 {
		return name
	}
	safe := []string{}
	for _, v := range dirs[:len(dirs)-1] {
		if v == "" || v == "." || v == ".." {
			continue
		}
		safe = append(safe, clean(v))
	}
	return strings.Join(append(safe, name), "/")
}
func uniquePath(name string, used map[string]bool) string {
	stem, ext := strings.TrimSuffix(name, path.Ext(name)), path.Ext(name)
	candidate := name
	for k := 2; used[strings.ToLower(candidate)]; k++ {
		candidate = fmt.Sprintf("%s (%d)%s", stem, k, ext)
	}
	used[strings.ToLower(candidate)] = true
	return candidate
}

// Allocate directories before leaves. A ZIP may be valid yet impossible to
// extract on Windows when a file and a parent directory occupy the same path.
func bundleNames(items []entry) []string {
	used := map[string]bool{"feidu-report.txt": true}
	dirs := map[string]string{}
	names := make([]string, len(items))
	for i, item := range items {
		parts := strings.Split(item.Relative, "/")
		logical, parent := "", ""
		for _, name := range parts[:len(parts)-1] {
			logical += name + "/"
			if dir, ok := dirs[logical]; ok {
				parent = dir
				continue
			}
			parent = uniquePath(parent+name, used) + "/"
			dirs[logical] = parent
		}
		names[i] = parent + parts[len(parts)-1]
	}
	for i, name := range names {
		names[i] = uniquePath(name, used)
	}
	return names
}

func bundle(w http.ResponseWriter, r *http.Request) {
	mu.Lock()
	snapshot := append([]entry(nil), files...)
	mu.Unlock()
	if r.URL.Query().Get("id") == "picked" {
		var err error
		snapshot, err = selection(snapshot, r.PostFormValue("ids"))
		if err != nil {
			fail(w, err.Error())
			return
		}
	}
	if len(snapshot) == 0 {
		fail(w, "共享区为空")
		return
	}
	w.Header().Set("Content-Type", "application/zip")
	w.Header().Set("Content-Disposition", "attachment; filename=Feidu.zip")
	z := zip.NewWriter(w)
	defer z.Close()
	names := bundleNames(snapshot)
	var report strings.Builder
	for index, item := range snapshot {
		if r.Context().Err() != nil {
			return
		}
		name := names[index]
		f, err := os.Open(item.path)
		if err != nil {
			fmt.Fprintln(&report, "文件已移走", name)
			continue
		}
		info, e := f.Stat()
		if e != nil || info.Size() != item.Size || !info.Mode().IsRegular() {
			f.Close()
			fmt.Fprintln(&report, "文件已变化", name)
			continue
		}
		writer, e := z.CreateHeader(&zip.FileHeader{Name: name, Method: zip.Store})
		if e != nil {
			f.Close()
			return
		}
		hash := sha256.New()
		n, e := io.CopyN(io.MultiWriter(writer, hash), f, item.Size)
		f.Close()
		if e != nil || n != item.Size {
			fmt.Fprintln(&report, "内容不完整", name)
			continue
		}
		actual := fmt.Sprintf("%x", hash.Sum(nil))
		if actual != item.Hash {
			fmt.Fprintln(&report, "内容与发送时不一致", actual, name)
		} else {
			fmt.Fprintln(&report, actual, name)
		}
	}
	if f, e := z.Create("Feidu-report.txt"); e == nil {
		io.WriteString(f, report.String())
	}
}

func discard(p *part) {
	p.lock.Lock()
	defer p.lock.Unlock()
	if p.completed {
		return
	}
	p.cancelled = true
	mu.Lock()
	delete(parts, p.ID)
	mu.Unlock()
	os.Remove(p.path)
}
