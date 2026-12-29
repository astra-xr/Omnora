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
	"time"
)

func TestSidecarSet(t *testing.T) {
	stub(t, func(req *http.Request) (*http.Response, error) {
		var b string
		switch req.URL.Path {
		case "/x/player/v2":
			b = `{"code":0,"data":{"subtitle":{"subtitles":[{"subtitle_url":"https://i0.hdslb.com/mock.json"}]}}}`
		case "/mock.json":
			b = `{"body":[{"from":0.125,"to":3.6,"content":"例题"}]}`
		case "/9.xml":
			b = `<i><d p="1.2,1,25">例题</d></i>`
		default:
			t.Errorf("unexpected path %s", req.URL.Path)
		}
		return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(b))}, nil
	})
	q := newQueue(t.TempDir(), "")
	q.cfg.Recipe = recipe{Meta: "json", Sub: "srt", Dan: "ass", Desc: "txt", Template: "测试/课程"}
	q.add("av2", false)
	j := q.jobs[0]
	v := video{Bvid: "BV1xx411c7mD", Title: "样本", Pages: []part{{Cid: 9}}}
	for i := 0; i < 2; i++ {
		_, e := q.outputs(context.Background(), j, v, 1, "样本", "", t.TempDir())
		if e != nil || len(j.Files) != 4 || j.Warning != "" {
			t.Fatal(e, j.Warning)
		}
		for _, f := range j.Files {
			b, e := os.ReadFile(f)
			if len(b) == 0 || e != nil || i > 0 && !strings.Contains(f, "课程 (2)") {
				t.Fatal(f, e)
			}
		}
	}
	ctx, c := context.WithCancel(context.Background())
	c()
	if _, e := q.outputs(ctx, j, v, 1, "样本", "", t.TempDir()); e == nil {
		t.Fatal("cancelled publish")
	}
	f, _ := os.ReadDir(filepath.Join(j.Dir, "测试"))
	if len(f) != 8 {
		t.Fatal("cancel affected files")
	}
}
func TestCollections(t *testing.T) {
	for _, l := range []string{"https://space.bilibili.com/123/favlist?fid=1", "https://space.bilibili.com/123/lists/23?type=series", "https://www.bilibili.com/list/345"} {
		if _, e := pageAddress("webList", l); e != nil {
			t.Fatal(l)
		}
	}
	if _, e := pageAddress("webList", "https://example.com/list/345"); e == nil {
		t.Fatal()
	}
	if (&portal{}).action(context.Background(), "webLater", "").Error == "" {
		t.Fatal("login required")
	}
}
func TestPauseRunning(t *testing.T) {
	started := make(chan bool, 1)
	stub(t, func(req *http.Request) (*http.Response, error) {
		started <- true
		<-req.Context().Done()
		return nil, req.Context().Err()
	})
	q := newQueue(t.TempDir(), "")
	q.add("av1", false)
	ctx, c := context.WithCancel(context.Background())
	done := make(chan bool)
	go func() { q.worker(ctx); done <- true }()
	<-started
	q.manage("pause", 1)
	for i := 0; i < 50 && q.snapshot().Jobs[0].State != "paused"; i++ {
		time.Sleep(10 * time.Millisecond)
	}
	if q.snapshot().Jobs[0].State != "paused" {
		t.Error("not paused")
	}
	c()
	<-done
}
func TestQueueDiskRedaction(t *testing.T) {
	dir := t.TempDir()
	q := newQueue(dir, "")
	q.restore(filepath.Join(dir, "settings.json"))
	q.add("https://www.bilibili.com/video/BV1xx411c7mD?tracking=secret&p=2", false)
	b, _ := os.ReadFile(q.db)
	if strings.Contains(string(b), "secret") || !json.Valid(b) {
		t.Fatal("tracking data retained or db invalid")
	}
}
func TestLimitCancellation(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	q.cfg.Rate = 1
	ctx, c := context.WithCancel(context.Background())
	c()
	if q.throttleWait(ctx, 8192) == nil {
		t.Fatal()
	}
}
func TestDirectAudio(t *testing.T) {
	old := client.Transport
	client.Transport = fake{}
	defer func() { client.Transport = old }()
	q := newQueue(t.TempDir(), "")
	q.cfg.Recipe = recipe{Audio: "m4a"}
	q.add("https://b23.tv/abc", false)
	path, e := q.run(context.Background(), q.jobs[0])
	if e != nil {
		t.Fatal(e)
	}
	got, _ := os.ReadFile(path)
	src, _ := os.ReadFile("testdata/a.mp4")
	if string(got) != string(src) {
		t.Fatal("audio changed")
	}
}
