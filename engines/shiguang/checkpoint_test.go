package main

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func mockPart(first, last, total int, body, tag string) *http.Response {
	h := http.Header{}
	h.Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", first, last, total))
	h.Set("ETag", tag)
	return &http.Response{StatusCode: 206, Header: h, ContentLength: int64(len(body)), Body: io.NopCloser(strings.NewReader(body))}
}
func testCheckpoint(t *testing.T, path, data, key string, total int, tag string) {
	t.Helper()
	cp := checkpoint{Key: key, Tag: tag, Digest: fmt.Sprintf("%x", sha256.Sum256([]byte(data))), Written: int64(len(data)), Total: int64(total), Done: len(data) == total}
	b, _ := json.Marshal(cp)
	if os.WriteFile(path, []byte(data), 0600) != nil || os.WriteFile(path+".json", b, 0600) != nil {
		t.Fatal("cache fixture")
	}
}

func TestCappedRangeResume(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	path := filepath.Join(q.dir, "video.mp4")
	data := strings.Repeat("0123456789abcdefghijklmnopqrstuvwxyz", 100)
	n := 0
	stub(t, func(r *http.Request) (*http.Response, error) {
		n++
		start := (n - 1) * 1024
		if start >= len(data) {
			t.Fatal("unexpected extra request")
		}
		if start > 0 && (r.Header.Get("Range") != fmt.Sprintf("bytes=%d-", start) || r.Header.Get("If-Range") != `"version"`) {
			t.Fatal(r.Header)
		}
		end := min(start+1024, len(data))
		return mockPart(start, end-1, len(data), data[start:end], `"version"`), nil
	})
	fetch := func() error {
		return q.fetch(context.Background(), "https://cdn.bilivideo.com/example", path, "", func(int64, int64, float64) {})
	}
	if err := fetch(); err != nil {
		t.Fatal(err)
	}
	got, _ := os.ReadFile(path)
	if string(got) != data || fetch() != nil || n != 4 {
		t.Fatal(n, len(got))
	}
}
func TestRejectBrokenSegments(t *testing.T) {
	for _, mode := range []string{"noValidator", "version", "overlap", "tooLong", "short", "differentTotal", "overflow", "trailing", "encoded"} {
		t.Run(mode, func(t *testing.T) {
			q := newQueue(t.TempDir(), "")
			path := filepath.Join(q.dir, "video.mp4")
			data := strings.Repeat("a", 64)
			n := 0
			stub(t, func(r *http.Request) (*http.Response, error) {
				n++
				if n == 1 {
					tag := `"one"`
					if mode == "noValidator" {
						tag = ""
					}
					return mockPart(0, 31, 64, data[:32], tag), nil
				}
				if n > 2 {
					t.Fatal(n)
				}
				res := mockPart(32, 63, 64, data[32:], `"one"`)
				switch mode {
				case "version":
					res.Header.Set("ETag", `"two"`)
				case "overlap":
					res.Header.Set("Content-Range", "bytes 31-63/64")
				case "tooLong":
					res.Header.Set("Content-Range", "bytes 32-53/64")
				case "short":
					res.Body = io.NopCloser(strings.NewReader(data[35:]))
				case "differentTotal":
					res.Header.Set("Content-Range", "bytes 32-63/65")
				case "overflow":
					res.Header.Set("Content-Range", "bytes 32-63/9223372036854775808")
				case "trailing":
					res.Header.Set("Content-Range", "bytes 32-63/64x")
				case "encoded":
					res.Header.Set("Content-Encoding", "gzip")
				}
				return res, nil
			})
			if e := q.fetch(context.Background(), "https://cdn.bilivideo.com/v", path, "", func(int64, int64, float64) {}); e == nil {
				t.Fatal("accepted invalid segment")
			}
			if cp, _ := readCheckpoint(path); cp.Done {
				t.Fatal("published invalid checkpoint")
			}
		})
	}
}
func TestMatchingBackupFirst(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	path := filepath.Join(q.dir, "video.mp4")
	backup := "https://backup.bilivideo.com/media"
	s := stream{Base: "https://main.bilivideo.com/media", Backup: []string{backup + "?new"}}
	data := strings.Repeat("abc", 20)
	testCheckpoint(t, path, data[:30], trackKey(backup+"?old", "0/0x0//0/0.000"), len(data), `"tag"`)
	stub(t, func(r *http.Request) (*http.Response, error) {
		if r.URL.Host != "backup.bilivideo.com" || r.Header.Get("Range") != "bytes=30-" {
			t.Fatal(r.URL.Host, r.Header)
		}
		return mockPart(30, 59, 60, data[30:], `"tag"`), nil
	})
	if e := q.transfer(context.Background(), s, path, func(int64, int64, float64) {}); e != nil {
		t.Fatal(e)
	}
}
func TestCacheInspectionReadOnly(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	j := &job{Dir: q.dir, Key: 1, Token: token(), State: "paused"}
	q.jobs = []*job{j}
	if e := os.Mkdir(j.cache(), 0700); e != nil {
		t.Fatal(e)
	}
	path := filepath.Join(j.cache(), "video.mp4")
	key := trackKey("url", "")
	testCheckpoint(t, path, strings.Repeat("v", 32), key, 64, `"private"`)
	testCheckpoint(t, filepath.Join(j.cache(), "audio.mp4"), strings.Repeat("a", 32), key, 32, "")
	check := func(state string) {
		t.Helper()
		d := q.checkCache(context.Background(), 1)
		rows := d["Tracks"].([]*cacheTrack)
		if len(rows) != 2 || rows[0].State != state || rows[1].State != "complete" {
			t.Fatal(d, rows[0])
		}
		b, _ := json.Marshal(d)
		if strings.Contains(string(b), "private") || strings.Contains(string(b), key) {
			t.Fatal("metadata exposed")
		}
	}
	check("resume")
	if e := os.WriteFile(path, []byte(strings.Repeat("x", 32)), 0600); e != nil {
		t.Fatal(e)
	}
	check("invalid")
	b, _ := os.ReadFile(path)
	if string(b) != strings.Repeat("x", 32) {
		t.Fatal("modified cache")
	}
	testCheckpoint(t, path, strings.Repeat("v", 32), key, 64, "")
	check("restart")
	j.State = "downloading"
	if q.checkCache(context.Background(), 1)["Error"] == nil {
		t.Fatal("accepted active job")
	}
	j.State = "failed"
	q.dir = t.TempDir()
	if q.checkCache(context.Background(), 1)["Moved"] != true {
		t.Fatal("changed directory ignored")
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if q.checkCache(ctx, 1)["Error"] == nil {
		t.Fatal("ignored cancellation")
	}
}

func TestRetryOriginalKeepsCacheAndDefault(t *testing.T) {
	original := t.TempDir()
	q := newQueue(original, "")
	if _, err := q.add("av1 av2", false); err != nil {
		t.Fatal(err)
	}
	j := q.jobs[0]
	j.State = "failed"
	q.jobs[1].State = "failed"
	key := j.Token
	dir := t.TempDir()
	q.dir = dir
	if e := os.Mkdir(j.cache(), 0700); e != nil {
		t.Fatal(e)
	}
	path := filepath.Join(j.cache(), "video.mp4")
	testCheckpoint(t, path, "abc", trackKey("url", ""), 45, `"1"`)
	if _, e := q.retryOriginal(j.Key, token()); e == nil || j.State != "failed" {
		t.Fatal("stale action")
	}
	report, e := q.retryOriginal(j.Key, key)
	if e != nil || report.Queued != 1 || j.Dir != original || j.Token != key || q.dir != dir || q.jobs[1].State != "failed" {
		t.Fatal(report, e, j)
	}
	if _, e := readCheckpoint(path); e != nil {
		t.Fatal(e)
	}
	if _, e := q.retryOriginal(j.Key, key); e == nil {
		t.Fatal("duplicate action")
	}
}

func TestRangeFileChangedBetweenRequests(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	path := filepath.Join(q.dir, "video.mp4")
	data := strings.Repeat("1", 32)
	n := 0
	stub(t, func(r *http.Request) (*http.Response, error) {
		n++
		if n == 1 {
			return mockPart(0, 31, 64, data, `"one"`), nil
		}
		if err := os.WriteFile(path, []byte(strings.Repeat("0", 32)), 0600); err != nil {
			t.Fatal(err)
		}
		return mockPart(32, 63, 64, data, `"one"`), nil
	})
	if err := q.fetch(context.Background(), "https://cdn.bilivideo.com/test", path, "", func(int64, int64, float64) {}); err == nil {
		t.Fatal("modified file accepted")
	}
	if cp, _ := readCheckpoint(path); cp.Done {
		t.Fatal("unexpected completed checkpoint")
	}
}
