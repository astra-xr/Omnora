package douyin

import (
	"context"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unicode/utf16"
)

var errUnavailable = errors.New("作品为私密或已删除，无法公开播放")
var errGallery = errors.New("这是图文作品，请粘贴视频作品链接")
var errNoMP4 = errors.New("没有收到完整 MP4，已丢弃响应")
var errNetwork = errors.New("访问抖音失败，请检查网络后重试")

const maxMovie int64 = 8 << 30
const pageUA = "Mozilla/5.0 (Linux; Android 12; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
const mediaUA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

func (c clip) restriction() error {
	if c.Unavailable {
		return errUnavailable
	}
	if c.Gallery {
		return errGallery
	}
	return nil
}

// Timeouts cover both a stalled connection and a server that stops mid-download.
var transport http.RoundTripper = &http.Transport{
	Proxy: http.ProxyFromEnvironment, DialContext: (&net.Dialer{Timeout: 10 * time.Second, KeepAlive: 30 * time.Second}).DialContext,
	TLSHandshakeTimeout: 10 * time.Second, ResponseHeaderTimeout: 18 * time.Second, IdleConnTimeout: 40 * time.Second, MaxIdleConns: 8, ForceAttemptHTTP2: true,
}

func fetchPage(ctx context.Context, link string) (string, clip) {
	u, _ := url.Parse(link)
	id := extractID(u)
	if !siteURL(u) {
		return "", clip{}
	}
	timeout := 9 * time.Second
	if id != "" {
		timeout = 6 * time.Second
	}
	client := http.Client{Timeout: timeout, Transport: transport, CheckRedirect: func(r *http.Request, via []*http.Request) error {
		if len(via) >= 5 || !siteURL(r.URL) || r.URL.Scheme != "https" {
			return http.ErrUseLastResponse
		}
		if v := extractID(r.URL); id == "" && v != "" {
			id = v
			return http.ErrUseLastResponse
		}
		if id != "" && extractID(r.URL) != id {
			return http.ErrUseLastResponse
		}
		return nil
	}}
	req, err := http.NewRequestWithContext(ctx, "GET", link, nil)
	if err != nil {
		return id, clip{}
	}
	req.Header.Set("User-Agent", pageUA)
	req.Header.Set("Accept", "text/html,application/xhtml+xml")
	req.Header.Set("Accept-Language", "zh-CN,zh;q=0.9")
	res, err := client.Do(req)
	if err != nil {
		return id, clip{}
	}
	defer res.Body.Close()
	if id == "" {
		id = extractID(res.Request.URL)
	}
	if res.StatusCode != 200 || id == "" {
		return id, clip{}
	}
	b, err := io.ReadAll(io.LimitReader(res.Body, 8<<20))
	if err != nil {
		return id, clip{}
	}
	return id, parsePage(b, id)
}

var unsafeChar = regexp.MustCompile(`[\\/:*?"<>|\x00-\x1f]`)

func basename(folder, id string, c clip) string {
	name := strings.Trim(unsafeChar.ReplaceAllString(tidy(strings.TrimSpace(c.Author+" "+c.Title), 92), "_"), ". ")
	if name == "" {
		name = "抖音视频"
	}
	cap := min(82, max(16, 216-len(utf16.Encode([]rune(folder)))-len(id)))
	a := []rune(name)
	for len(a) > 0 && (len(utf16.Encode(a)) > cap || len(string(a)) > 192) {
		a = a[:len(a)-1]
	}
	return strings.TrimRight(string(a), ". ") + " [" + id + "]"
}
func commitFile(tmp, dir, stem string) (string, error) {
	// A hard link publishes a complete file atomically and never replaces an existing file.
	for i := 0; i < 999; i++ {
		n := stem
		if i > 0 {
			n += fmt.Sprintf(" (%d)", i+1)
		}
		path := filepath.Join(dir, n+".mp4")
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

type progress func(int64, int64, float64)
type localError struct{ error }

func fetchMovie(ctx context.Context, s candidate, dir, stem, ua string, update progress) (string, error) {
	raw := cleanMedia(s.URL)
	if raw == "" {
		return "", errors.New("播放地址不符合无水印筛选条件")
	}
	ctx, cancel := context.WithTimeout(ctx, 45*time.Minute)
	defer cancel()
	client := http.Client{Transport: transport, CheckRedirect: func(r *http.Request, via []*http.Request) error {
		if len(via) > 6 || r.URL.Scheme != "https" || cleanMedia(r.URL.String()) == "" {
			return http.ErrUseLastResponse
		}
		r.Header.Set("Referer", "https://www.douyin.com/")
		return nil
	}}
	req, e := http.NewRequestWithContext(ctx, "GET", raw, nil)
	if e != nil {
		return "", errNetwork
	}
	if ua == "" {
		ua = mediaUA
	}
	req.Header.Set("User-Agent", ua)
	req.Header.Set("Referer", "https://www.douyin.com/")
	req.Header.Set("Accept", "video/mp4,video/*;q=0.9,*/*;q=0.1")
	req.Header.Set("Accept-Encoding", "identity")
	r, e := client.Do(req)
	if e != nil {
		return "", errNetwork
	}
	defer r.Body.Close()
	total := r.ContentLength
	if r.StatusCode == 206 {
		var lo, hi, full int64
		if n, _ := fmt.Sscanf(r.Header.Get("Content-Range"), "bytes %d-%d/%d", &lo, &hi, &full); n != 3 || lo != 0 || hi+1 != full || full <= 0 {
			return "", errNoMP4
		}
		total = full
	} else if r.StatusCode != 200 {
		return "", fmt.Errorf("播放地址不可用（HTTP %d），请重新解析", r.StatusCode)
	}
	typ := strings.ToLower(r.Header.Get("Content-Type"))
	if strings.HasPrefix(typ, "text/") || strings.Contains(typ, "json") || strings.HasPrefix(typ, "audio/") {
		return "", errNoMP4
	}
	if total > maxMovie {
		return "", errors.New("视频超过单个文件 8 GB 的限制")
	}
	f, e := os.CreateTemp(dir, ".shiguang-*.part")
	if e != nil {
		return "", localError{errors.New("无法在保存目录创建文件，请检查权限")}
	}
	tmp := f.Name()
	defer func() { f.Close(); os.Remove(tmp) }()
	buf := make([]byte, 128<<10)
	var count, prev int64
	last := time.Now()
	idle := time.AfterFunc(30*time.Second, cancel)
	defer idle.Stop()
	for {
		n, readErr := r.Body.Read(buf)
		if n > 0 {
			idle.Reset(30 * time.Second)
			count += int64(n)
			if count > maxMovie {
				return "", errNoMP4
			}
			if _, e = f.Write(buf[:n]); e != nil {
				return "", localError{errors.New("写入失败，请检查磁盘空间和权限")}
			}
			if count >= 8 && count-int64(n) < 8 {
				var sig [4]byte
				if _, e = f.ReadAt(sig[:], 4); e != nil || string(sig[:]) != "ftyp" {
					return "", errNoMP4
				}
			}
			if d := time.Since(last); d >= 220*time.Millisecond {
				update(count, total, float64(count-prev)/d.Seconds())
				prev = count
				last = time.Now()
			}
		}
		if readErr == io.EOF {
			break
		}
		if readErr != nil {
			return "", errors.New("下载中断，临时文件已清理，请重试")
		}
	}
	if total > 0 && count != total {
		return "", errNoMP4
	}
	if e = verifyMP4(f, count); e != nil {
		return "", e
	}
	if e = f.Close(); e != nil {
		return "", localError{errors.New("文件写入未完成，请检查磁盘空间")}
	}
	if ctx.Err() != nil {
		return "", ctx.Err()
	}
	path, e := commitFile(tmp, dir, stem)
	if e != nil {
		return "", localError{errors.New("文件保存失败，请选择较短且可写的目录")}
	}
	update(count, count, 0)
	return path, nil
}
func resolution(s candidate) string {
	if s.Width > 0 && s.Height > 0 {
		return strconv.Itoa(s.Width) + " × " + strconv.Itoa(s.Height)
	}
	return "MP4"
}
