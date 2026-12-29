package main

import (
	"archive/zip"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

type mockTransport func(*http.Request) (*http.Response, error)

func (m mockTransport) RoundTrip(r *http.Request) (*http.Response, error) { return m(r) }
func stub(t *testing.T, m mockTransport) {
	old := client.Transport
	client.Transport = m
	t.Cleanup(func() { client.Transport = old })
}
func TestResume(t *testing.T) {
	for _, mode := range []string{"honor", "ignore", "wrong"} {
		t.Run(mode, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "a")
			q := newQueue(t.TempDir(), "")
			q.cfg.Rate = 0
			data := strings.Repeat("12345678", 512)
			called := 0
			stub(t, func(r *http.Request) (*http.Response, error) {
				called++
				h := http.Header{}
				h.Set("ETag", `"1"`)
				code := 200
				s := data
				if called == 1 {
					s = data[:200]
				} else {
					if r.Header.Get("Range") != "bytes=200-" || r.Header.Get("If-Range") != `"1"` {
						t.Error("missing range")
					}
					if mode != "ignore" {
						code = 206
						s = data[200:]
						h.Set("Content-Range", "bytes 200-4095/4096")
						if mode == "wrong" {
							h.Set("ETag", `"changed"`)
						}
					}
				}
				return &http.Response{StatusCode: code, ContentLength: int64(len(data)), Header: h, Body: io.NopCloser(strings.NewReader(s))}, nil
			})
			fetch := func() error {
				return q.fetch(context.Background(), "https://cdn.bilivideo.com/f", path, "", func(int64, int64, float64) {})
			}
			if fetch() == nil {
				t.Fatal("truncated accepted")
			}
			e := fetch()
			if mode == "wrong" {
				if e == nil {
					t.Fatal("changed tag accepted")
				}
				return
			}
			b, _ := os.ReadFile(path)
			if e != nil || string(b) != data {
				t.Fatal(e, len(b))
			}
			if fetch() != nil || called != 2 {
				t.Fatal("complete cache missed")
			}
		})
	}
}
func TestMixedRestore(t *testing.T) {
	dir := t.TempDir()
	q := newQueue(dir, "")
	cfg := filepath.Join(dir, "settings.json")
	q.restore(cfg)
	if n, e := q.add("av123 https://v.douyin.com/abc123/ https://www.douyin.com/video/12345678912345", false); n != 3 || e != nil {
		t.Fatal(n, e)
	}
	q.manage("pauseAll", 0)
	b := newQueue(dir, "")
	b.restore(cfg)
	if len(b.jobs) != 3 || b.jobs[1].State != "paused" {
		t.Fatal(b.snapshot())
	}
	b.manage("resumeAll", 0)
	j, _ := b.choose(context.Background())
	if j == nil {
		t.Fatal("not resumed")
	}
	defer j.cancel()
	k, _ := b.choose(context.Background())
	defer k.cancel()
	if x, _ := b.choose(context.Background()); x != nil {
		t.Fatal("concurrency cap")
	}
}
func TestHistory(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	q.restore(filepath.Join(q.dir, "settings.json"))
	q.add("av2", false)
	s := filepath.Join(q.dir, "sample")
	os.WriteFile(s, []byte("test"), 0600)
	q.history = []record{{Link: "av2?p=1", Recipe: q.cfg.Recipe, File: s}}
	q.jobs = nil
	q.save()
	b := newQueue(q.dir, "")
	b.restore(filepath.Join(q.dir, "settings.json"))
	if _, e := b.add("av2", false); e == nil {
		t.Fatal("history ignored")
	}
	os.Remove(s)
	if _, e := b.add("av2", false); e != nil {
		t.Fatal(e)
	}
}
func TestSelect(t *testing.T) {
	var x playback
	x.Dash.Video = []stream{{Width: 3840, Height: 2160, Codecs: "hev1", Frame: "60", ID: 125}, {Width: 1920, Height: 1080, Codecs: "avc1", Frame: "30000/1001"}}
	x.Dash.Audio = []stream{{Bandwidth: 192000}}
	r := recipe{Height: 1080, FPS: 30, Codec: "avc", Video: "mp4", Strict: true}
	a, _, e := selectStreams(x, r, false)
	if e != nil || a[0].Height != 1080 {
		t.Fatal(e)
	}
	r.Range = "hdr"
	if _, _, e = selectStreams(x, r, false); e == nil {
		t.Fatal("strict failed")
	}
}
func TestPathAndExports(t *testing.T) {
	dir := t.TempDir()
	j := &job{Dir: dir, Recipe: recipe{Template: "../{UP主}/{视频标题}"}}
	var v video
	v.Owner.Name = "../../"
	out, stem := destination(j, v, 1, "A:B")
	rel, _ := filepath.Rel(dir, out)
	if !filepath.IsLocal(rel) || strings.Contains(stem, ":") {
		t.Fatal(out, stem)
	}
	rows := [][]string{{"标题", "作者"}, {"测试&<数据>", "=公式"}}
	if !bytes.Contains(csvBytes(rows), []byte("'=公式")) {
		t.Fatal("csv escaping")
	}
	b := xlsx(rows)
	r, e := zip.NewReader(bytes.NewReader(b), int64(len(b)))
	if e != nil || len(r.File) != 5 {
		t.Fatal(e)
	}
	if file := os.Getenv("TEST_XLSX"); file != "" {
		os.WriteFile(file, b, 0600)
	}
}
func TestSubtitles(t *testing.T) {
	l := []line{{0.15, 2.8, "中文"}}
	if !strings.Contains(string(renderText(l, "srt", false)), "00:00:00,150 --> 00:00:02,800") {
		t.Fatal()
	}
	if !strings.Contains(string(renderText(l, "ass", true)), "move(") {
		t.Fatal()
	}
}
func TestPool(t *testing.T) {
	var activeCount, peak, tries, entered atomic.Int32
	// Keep the first successful request open until a second handler starts.
	// A fixed sleep made this test depend on scheduler timing under load.
	overlap := make(chan struct{})
	stub(t, func(req *http.Request) (*http.Response, error) {
		id := req.URL.Query().Get("aid")
		if id == "1" && tries.Add(1) == 1 {
			return nil, fmt.Errorf("temporary")
		}
		n := activeCount.Add(1)
		defer activeCount.Add(-1)
		for old := peak.Load(); n > old; old = peak.Load() {
			if peak.CompareAndSwap(old, n) {
				break
			}
		}
		if entered.Add(1) == 2 {
			close(overlap)
		}
		select {
		case <-overlap:
		case <-req.Context().Done():
			return nil, req.Context().Err()
		case <-time.After(3 * time.Second):
			t.Error("no concurrent request reached the handler")
			return nil, fmt.Errorf("concurrency check timed out")
		}
		s := fmt.Sprintf(`{"code":0,"data":{"bvid":"BV1xx411c7m%s","title":"示例","pages":[{"cid":1}]}}`, id)
		return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(s))}, nil
	})
	q := newQueue(t.TempDir(), "")
	q.cfg.Recipe = recipe{Meta: "json"}
	q.cfg.Workers = 3
	q.add("av1 av2 av3 av4", false)
	ctx, cancel := context.WithCancel(context.Background())
	end := make(chan bool)
	go func() { q.worker(ctx); end <- true }()
	defer func() { cancel(); <-end }()
	for i := 0; i < 150; i++ {
		q.mu.Lock()
		n := len(q.history)
		q.mu.Unlock()
		if n == 4 {
			break
		}
		time.Sleep(30 * time.Millisecond)
	}
	q.mu.Lock()
	defer q.mu.Unlock()
	if len(q.history) != 4 || tries.Load() != 2 || peak.Load() < 2 || peak.Load() > 3 {
		t.Fatal(len(q.history), peak.Load(), tries.Load())
	}
}
func TestConversion(t *testing.T) {
	if ffmpeg() == "" || os.Getenv("TEST_MEDIA") == "" {
		t.Skip()
	}
	for _, ext := range []string{"mp3", "m4a", "flac"} {
		q := newQueue(t.TempDir(), "")
		q.cfg.Recipe = recipe{Video: "mkv", Audio: ext, Desc: "md", Meta: "csv", Cover: "webp", Workflow: "compress"}
		q.add("av2", false)
		j := q.jobs[0]
		var v video
		v.Pages = []part{{}}
		v.Title = "示例"
		path, e := q.outputs(context.Background(), j, v, 1, v.Title, os.Getenv("TEST_MEDIA"), t.TempDir())
		if e != nil || len(j.Files) != 6 {
			t.Fatal(path, j.Warning, e)
		}
	}
}
func TestManifest(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	q.cfg.Recipe = recipe{Meta: "json", Workflow: "handoff"}
	q.add("av2", false)
	j := q.jobs[0]
	var v video
	v.Pages = []part{{}}
	_, e := q.outputs(context.Background(), j, v, 1, "示例", "", t.TempDir())
	if e != nil || len(j.Files) != 2 {
		t.Fatal(e)
	}
	b, _ := os.ReadFile(j.Files[1])
	if !json.Valid(b) || !strings.Contains(string(b), "shiguang.files.v1") {
		t.Fatal()
	}
}
