package main

import (
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"unicode/utf16"
)

var errNoMP4 = errors.New("文件不是完整 MP4，请重试或更换视频")
var unsafeChar = regexp.MustCompile(`[\\/:*?"<>|\x00-\x1f]`)

func basename(folder, id string, c job) string {
	name := strings.Trim(unsafeChar.ReplaceAllString(strings.TrimSpace(c.Author+" "+c.Title), "_"), ". ")
	if name == "" {
		name = "B站视频"
	}
	cap := min(82, max(16, 216-len(utf16.Encode([]rune(folder)))-len(id)))
	a := []rune(name)
	for len(a) > 0 && (len(utf16.Encode(a)) > cap || len(string(a)) > 192) {
		a = a[:len(a)-1]
	}
	return strings.TrimRight(string(a), ". ") + " [" + id + "]"
}
func publish(tmp, dir, stem, ext string) (string, error) {
	// A hard link publishes a complete file atomically and never replaces an existing file.
	for i := 0; i < 999; i++ {
		n := stem
		if i > 0 {
			n += fmt.Sprintf(" (%d)", i+1)
		}
		path := filepath.Join(dir, n+ext)
		err := os.Link(tmp, path)
		if err == nil {
			return path, nil
		}
		if os.IsExist(err) {
			continue
		}
		// exFAT and some network shares do not support hard links.
		out, e := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0644)
		if os.IsExist(e) {
			continue
		}
		if e != nil {
			return "", e
		}
		src, e := os.Open(tmp)
		if e == nil {
			_, e = io.Copy(out, src)
			src.Close()
		}
		if ce := out.Close(); e == nil {
			e = ce
		}
		if e != nil {
			os.Remove(path)
			return "", e
		}
		return path, nil
	}
	return "", errors.New("同名文件太多，请更换文件夹")
}
func boxAt(f *os.File, off, end int64) (kind string, body, next int64, ok bool) {
	var buf [16]byte
	if end-off < 8 {
		return
	}
	if _, e := f.ReadAt(buf[:8], off); e != nil {
		return
	}
	l := int64(binary.BigEndian.Uint32(buf[:4]))
	hdr := int64(8)
	if l == 1 {
		if end-off < 16 {
			return
		}
		if _, e := f.ReadAt(buf[8:], off+8); e != nil {
			return
		}
		l = int64(binary.BigEndian.Uint64(buf[8:]))
		hdr = 16
	} else if l == 0 {
		l = end - off
	}
	if l < hdr || l > end-off {
		return
	}
	return string(buf[4:8]), off + hdr, off + l, true
}
func verifyMP4(f *os.File, size int64) error {
	var video, mdat, ftyp bool
	budget := 30000
	var scan func(int64, int64, string) bool
	scan = func(start, end int64, parent string) bool {
		for off := start; off < end; {
			if budget <= 0 {
				return false
			}
			budget--
			k, p, n, ok := boxAt(f, off, end)
			if !ok {
				return false
			}
			if off == 0 && k != "ftyp" {
				return false
			}
			switch {
			case parent == "" && k == "ftyp":
				ftyp = n-p >= 8
			case parent == "" && k == "mdat":
				mdat = mdat || n-p > 0
			case parent == "" && k == "moov", parent == "moov" && k == "trak", parent == "trak" && k == "mdia":
				if !scan(p, n, k) {
					return false
				}
			case parent == "mdia" && k == "hdlr" && n-p >= 12:
				var b [4]byte
				if _, e := f.ReadAt(b[:], p+8); e == nil && string(b[:]) == "vide" {
					video = true
				}
			}
			off = n
		}
		return true
	}
	if !scan(0, size, "") || !ftyp || !mdat || !video {
		return errNoMP4
	}
	return nil
}
