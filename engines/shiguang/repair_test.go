package main

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRepairAfterRestart(t *testing.T) {
	dir := t.TempDir()
	cfg := filepath.Join(dir, "settings.json")
	q := newQueue(dir, "")
	q.restore(cfg)
	q.cfg.Recipe = recipe{Video: "mp4", Sub: "srt", Template: "{UP主}/课程", Workflow: "handoff"}
	_, e := q.add("https://b23.tv/abc", false)
	if e != nil {
		t.Fatal(e)
	}
	subOk := false
	calls := 0
	stub(t, func(req *http.Request) (*http.Response, error) {
		var s string
		switch req.URL.Path {
		case "/x/player/v2":
			s = `{"code":0,"data":{"subtitle":{"subtitles":[]}}}`
			if subOk {
				s = `{"code":0,"data":{"subtitle":{"subtitles":[{"subtitle_url":"https://i0.hdslb.com/test.json"}]}}}`
			}
		case "/test.json":
			s = `{"body":[{"from":1,"to":2,"content":"测试修复"}]}`
		default:
			if req.URL.Path == "/x/player/playurl" {
				calls++
			}
			return fake{}.RoundTrip(req)
		}
		return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(s))}, nil
	})
	ctx := context.Background()
	j, c := q.choose(ctx)
	q.execute(ctx, c, j)
	if j.State != "partial" || len(j.Files) != 1 || calls != 1 {
		t.Fatal(j.State, j.Note, calls)
	}
	mp4 := j.Files[0]
	before, _ := os.Stat(mp4)
	next := newQueue(t.TempDir(), "")
	next.restore(cfg)
	subOk = true
	if n, _ := next.retryFailed(); n != 1 {
		t.Fatal(n)
	}
	j, c = next.choose(ctx)
	next.execute(ctx, c, j)
	if j.State != "done" || len(j.Files) != 3 || calls != 1 || len(next.history) != 1 || next.history[0].Note != "" {
		t.Fatal(j.State, j.Files, calls, next.history)
	}
	after, _ := os.Stat(mp4)
	if !os.SameFile(before, after) || !strings.HasSuffix(j.Files[1], "课程.sub.srt") {
		t.Fatal(j.Files)
	}
}
func TestLegacyPartial(t *testing.T) {
	dir := t.TempDir()
	q := newQueue(dir, "")
	cfg := filepath.Join(dir, "settings.json")
	q.restore(cfg)
	q.add("av2", false)
	j := q.jobs[0]
	j.State = "done"
	j.Warning = "字幕失败"
	q.save()
	b := newQueue(dir, "")
	b.restore(cfg)
	if b.jobs[0].State != "partial" {
		t.Fatal(b.snapshot())
	}
}
func TestRepairMissingVideo(t *testing.T) {
	j := job{Repair: true, Dir: t.TempDir(), Recipe: recipe{Video: "mp4", Audio: "mp3", Sub: "ass", Workflow: "compress"}}
	for _, ext := range []string{".mp3", ".small.mp4", ".sub.ass"} {
		f := filepath.Join(j.Dir, "test"+ext)
		os.WriteFile(f, []byte("sample"), 0600)
		j.Files = append(j.Files, f)
	}
	r, old := remaining(&j)
	if !old.needMedia(r) || r.Video != "mp4" || r.Sub+r.Audio+r.Workflow != "" {
		t.Fatal(r, old)
	}
}
func TestCheckpointIntegrity(t *testing.T) {
	for _, mode := range []string{"changed", "extra", "expired", "missingTag", "complete"} {
		t.Run(mode, func(t *testing.T) {
			dir := t.TempDir()
			q := newQueue(dir, "")
			dest := filepath.Join(dir, "a")
			data := strings.Repeat("a", 100)
			n := 0
			stub(t, func(req *http.Request) (*http.Response, error) {
				n++
				h := http.Header{}
				h.Set("ETag", `"1"`)
				s := data
				code := 200
				if n == 1 && mode != "complete" {
					s = data[:30]
				}
				if n == 2 {
					if mode == "changed" || mode == "complete" {
						if req.Header.Get("Range") != "" {
							t.Error("accepted corrupted cache")
						}
					} else {
						if req.Header.Get("Range") != "bytes=30-" {
							t.Error("lost valid checkpoint")
						}
						code = 206
						s = data[30:]
						h.Set("Content-Range", "bytes 30-99/100")
						if mode == "expired" {
							code = 416
							s = ""
						}
						if mode == "missingTag" {
							h.Del("ETag")
						}
					}
				}
				return &http.Response{StatusCode: code, Header: h, Body: io.NopCloser(strings.NewReader(s)), ContentLength: 100}, nil
			})
			fetch := func() error {
				return q.fetch(context.Background(), "https://cdn.bilivideo.com/t?signature=secret", dest, "", func(int64, int64, float64) {})
			}
			first := fetch()
			if (first == nil) != (mode == "complete") {
				t.Fatal(first)
			}
			b, _ := os.ReadFile(dest + ".json")
			if strings.Contains(string(b), "secret") || !json.Valid(b) {
				t.Fatal("invalid checkpoint")
			}
			switch mode {
			case "changed", "complete":
				b, _ = os.ReadFile(dest)
				b[0] = 'z'
				os.WriteFile(dest, b, 0600)
			case "extra":
				os.WriteFile(dest, []byte(data[:30]+"junk"), 0600)
			}
			err := fetch()
			if mode == "missingTag" {
				if err == nil {
					t.Fatal("unvalidated range")
				}
				return
			}
			got, _ := os.ReadFile(dest)
			if err != nil || string(got) != data {
				t.Fatal(err, string(got))
			}
		})
	}
}
func TestVariantIsolation(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	n := 0
	path := filepath.Join(q.dir, "track")
	stub(t, func(r *http.Request) (*http.Response, error) {
		n++
		return &http.Response{StatusCode: 200, ContentLength: 40, Body: io.NopCloser(strings.NewReader(strings.Repeat("v", 40)))}, nil
	})
	for _, v := range []string{"720", "720", "1080"} {
		if e := q.fetchTrack(context.Background(), "https://cdn.bilivideo.com/play", path, "", v, func(int64, int64, float64) {}); e != nil {
			t.Fatal(e)
		}
	}
	if n != 2 {
		t.Fatal(n)
	}
}
