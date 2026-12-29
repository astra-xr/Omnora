package main

import (
	"biliglow/douyin"
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"hash"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"
)

type checkpoint struct {
	Key, Tag string
	Digest   string
	Written  int64
	Total    int64
	Done     bool
}

func (q *queue) throttleWait(ctx context.Context, k int) error {
	q.mu.Lock()
	rate := q.cfg.Rate
	if rate == 0 {
		q.mu.Unlock()
		return nil
	}
	now := time.Now()
	if q.throttle.Before(now) {
		q.throttle = now
	}
	q.throttle = q.throttle.Add(time.Duration(k) * time.Second / time.Duration(rate*1024))
	wait := q.throttle.Sub(now)
	q.mu.Unlock()
	select {
	case <-time.After(wait):
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}
func (q *queue) fetch(ctx context.Context, u, path, ua string, cb func(int64, int64, float64)) error {
	return q.fetchTrack(ctx, u, path, ua, "", cb)
}
func trackKey(u, variant string) string {
	return fmt.Sprintf("%x", sha256.Sum256([]byte(strings.Split(u, "?")[0]+"|"+variant)))
}

var rangeHeader = regexp.MustCompile(`(?i)^bytes ([0-9]+)-([0-9]+)/([0-9]+)$`)

func parseSpan(raw string, offset int64) (int64, int64, bool) {
	parts := rangeHeader.FindStringSubmatch(raw)
	if parts == nil {
		return 0, 0, false
	}
	a, e1 := strconv.ParseInt(parts[1], 10, 64)
	b, e2 := strconv.ParseInt(parts[2], 10, 64)
	n, e3 := strconv.ParseInt(parts[3], 10, 64)
	if e1 != nil || e2 != nil || e3 != nil || a != offset || b < a || b >= n {
		return 0, 0, false
	}
	return b + 1, n, true
}

var expiredRange = errors.New("续传位置已失效")

func (q *queue) fetchTrack(ctx context.Context, u, path, ua, variant string, cb func(int64, int64, float64)) error {
	key := trackKey(u, variant)
	digest := sha256.New()
	cp, e := readCheckpoint(path)
	if e != nil || cp.Key != key || verifyPrefix(ctx, path, cp, digest) != nil || !cp.Done && cp.Tag == "" {
		cp = checkpoint{Key: key}
		digest.Reset()
	}
	if ctx.Err() != nil {
		return ctx.Err()
	}
	if cp.Done {
		cb(cp.Total, cp.Total, 0)
		return nil
	}
	// One digest across responses, one live response at a time. Never rehash
	// the growing prefix on each segment or follow repeated 416s forever.
	restarted := false
	for step := 0; step < 4096; step++ {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		err := q.fetchPart(ctx, u, path, ua, &cp, digest, cb)
		if err == expiredRange && !restarted {
			restarted = true
			cp = checkpoint{Key: key}
			digest.Reset()
			continue
		}
		if err != nil || cp.Done {
			return err
		}
	}
	return errors.New("服务器分段过多，已保留进度，请稍后继续")
}

func (q *queue) fetchPart(ctx context.Context, u, path, ua string, cp *checkpoint, digest hash.Hash, cb func(int64, int64, float64)) error {
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	meta := path + ".json"
	offset := cp.Written
	idle := time.AfterFunc(45*time.Second, cancel)
	defer idle.Stop()
	req, e := http.NewRequestWithContext(ctx, "GET", u, nil)
	if e != nil {
		return errNoMP4
	}
	req.Header.Set("Accept-Encoding", "identity")
	if offset > 0 {
		req.Header.Set("Range", fmt.Sprintf("bytes=%d-", offset))
		req.Header.Set("If-Range", cp.Tag)
	}
	var r *http.Response
	if ua != "" {
		r, e = douyin.Media(req, ua)
	} else {
		req.Header.Set("Referer", "https://www.bilibili.com/")
		req.Header.Set("User-Agent", "BiliGlow/2.0.8")
		r, e = client.Do(req)
	}
	if e != nil {
		return errors.New("网络连接失败，请重试")
	}
	defer r.Body.Close()
	total := r.ContentLength
	end := total
	tag := r.Header.Get("ETag")
	if tag == "" || strings.HasPrefix(tag, "W/") {
		tag = r.Header.Get("Last-Modified")
	}
	switch r.StatusCode {
	case 200:
		offset = 0
		digest.Reset()
	case 206:
		var valid bool
		end, total, valid = parseSpan(r.Header.Get("Content-Range"), offset)
		if !valid || offset > 0 && (cp.Total != total || tag != cp.Tag) {
			os.Remove(meta)
			return errors.New("续传校验失败，文件可能已更新，请重试")
		}
		if end < total && tag == "" {
			return errors.New("媒体分段缺少版本标记，无法安全续传")
		}
	default:
		if r.StatusCode == 416 && offset > 0 {
			return expiredRange
		}
		return fmt.Errorf("媒体请求 HTTP %d", r.StatusCode)
	}
	if encoding := r.Header.Get("Content-Encoding"); encoding != "" && !strings.EqualFold(encoding, "identity") {
		return errors.New("媒体响应编码异常，无法安全续传")
	}
	if strings.HasPrefix(r.Header.Get("Content-Type"), "text/") {
		return errNoMP4
	}
	if total > offset {
		if free := freeSpace(filepath.Dir(path)); free > 0 && free < uint64(total-offset) {
			return errors.New("磁盘可用空间不足，无法写入剩余内容")
		}
	}
	if st, e := os.Lstat(path); e == nil && !st.Mode().IsRegular() {
		return errors.New("缓存路径异常，请取消并重建任务")
	}
	flags := os.O_CREATE | os.O_WRONLY
	if offset == 0 {
		flags |= os.O_TRUNC
	}
	f, e := os.OpenFile(path, flags, 0600)
	if e != nil {
		return errors.New("无法写入临时文件")
	}
	defer f.Close()
	if offset > 0 {
		st, err := f.Stat()
		if err != nil || st.Size() < offset || st.Size() > offset && f.Truncate(offset) != nil {
			return errors.New("缓存长度异常，无法继续写入")
		}
		if _, e = f.Seek(offset, io.SeekStart); e != nil {
			return e
		}
		cb(offset, total, 0)
	}
	n, prev := offset, offset
	save := func(done bool) error {
		*cp = checkpoint{Key: cp.Key, Tag: tag, Total: total, Done: done, Written: n, Digest: fmt.Sprintf("%x", digest.Sum(nil))}
		b, _ := json.Marshal(cp)
		return atomicFile(meta, b)
	}
	if e = save(false); e != nil {
		return e
	}
	saved := false
	defer func() {
		if !saved && n > offset && n < total {
			save(false)
		}
	}()
	lastCheckpoint := n
	start := time.Now()
	buf := make([]byte, 32768)
	for {
		k, er := r.Body.Read(buf)
		if k > 0 {
			if ctx.Err() != nil {
				return ctx.Err()
			}
			if end >= 0 && int64(k) > end-n {
				return errors.New("媒体响应超过声明的分段范围")
			}
			idle.Stop()
			if e = q.throttleWait(ctx, k); e != nil {
				return e
			}
			idle.Reset(45 * time.Second)
			if _, e = f.Write(buf[:k]); e != nil {
				return errors.New("写入失败，请检查磁盘空间和权限")
			}
			digest.Write(buf[:k])
			n += int64(k)
			if n-lastCheckpoint >= 16<<20 && n < total {
				if e = save(false); e != nil {
					return e
				}
				lastCheckpoint = n
			}
			if d := time.Since(start); d > 250*time.Millisecond {
				cb(n, total, float64(n-prev)/d.Seconds())
				prev = n
				start = time.Now()
			}
		}
		if er == io.EOF {
			break
		}
		if er != nil {
			return errors.New("网络中断，请重试或检查断点")
		}
	}
	if ctx.Err() != nil {
		return ctx.Err()
	}
	if end >= 0 && n != end {
		return errors.New("网络传输不完整，请重试或检查断点")
	}
	if end < total {
		if e = f.Sync(); e != nil {
			return e
		}
		e = save(false)
		saved = e == nil
		return e
	}
	if n < 16 || total >= 0 && total != n {
		return errNoMP4
	}
	if e = f.Sync(); e != nil {
		return e
	}
	// After appending across requests, check the assembled bytes against
	// the streaming digest before allowing the cache to be marked complete.
	if offset > 0 {
		sum, err := digestFile(ctx, path)
		if err != nil {
			return err
		}
		if sum != fmt.Sprintf("%x", digest.Sum(nil)) {
			os.Remove(meta)
			return errors.New("续传校验失败，缓存文件已改变，请重试")
		}
	}
	total = n
	cb(n, n, 0)
	e = save(true)
	saved = e == nil
	return e
}
