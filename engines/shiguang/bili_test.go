package main

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestInputs(t *testing.T) {
	a := extractInputs("【分享】https://www.bilibili.com/video/BV1xx411c7mD/?spm=1&p=2，av42 BV1xx411c7mD?p=2 https://b23.tv/Ab123")
	if len(a) != 3 || a[0].ID != "BV1xx411c7mD?p=2" || a[1].ID != "av42?p=1" || a[2].URL != "https://b23.tv/Ab123" {
		t.Fatal(a)
	}
	if len(extractInputs("BV123 AVabc")) != 0 {
		t.Fatal()
	}
}
func TestHost(t *testing.T) {
	for _, u := range []string{"https://example.com", "https://a.bilivideo.com.evil.net", "http://127.0.0.1", "https://user@a.bilivideo.com"} {
		if mediaURL(u) != "" {
			t.Fatal(u)
		}
	}
}
func TestChoice(t *testing.T) {
	ss := []stream{{Height: 1080, Codecs: "hev1"}, {Height: 720, Codecs: "avc1"}}
	if pick(ss, false).Height != 1080 || pick(ss, true).Height != 720 {
		t.Fatal()
	}
}

type fake struct{}

func (fake) RoundTrip(r *http.Request) (*http.Response, error) {
	s := ""
	status := 200
	h := http.Header{}
	switch r.URL.Path {
	case "/abc":
		status = 302
		h.Set("Location", "https://www.bilibili.com/video/BV1xx411c7mD?p=2")
	case "/x/web-interface/view":
		s = `{"code":0,"data":{"bvid":"BV1xx411c7mD","title":"测试/视频","owner":{"name":"测试"},"pages":[{"cid":1},{"cid":2,"part":"第二节"}]}}`
	case "/x/player/playurl":
		if r.URL.Query().Get("cid") != "2" {
			return nil, fmt.Errorf("wrong part")
		}
		s = `{"code":0,"data":{"dash":{"video":[{"baseUrl":"https://cdn.bilivideo.com/v"}],"audio":[{"base_url":"https://cdn.bilivideo.com/a"}]}}}`
	case "/v", "/a":
		b, e := os.ReadFile("testdata" + r.URL.Path + ".mp4")
		if e != nil {
			return nil, e
		}
		s = string(b)
	default:
		return nil, fmt.Errorf("unexpected request")
	}
	return &http.Response{StatusCode: status, Header: h, Body: io.NopCloser(strings.NewReader(s)), ContentLength: int64(len(s)), Request: r}, nil
}
func TestFlow(t *testing.T) {
	old := client.Transport
	client.Transport = fake{}
	defer func() { client.Transport = old }()
	ctx := context.Background()
	if _, _, e := lookup(ctx, "av42?p=3"); e == nil {
		t.Fatal()
	}
	q := newQueue(t.TempDir(), "")
	if n, e := q.add("https://b23.tv/abc", true); e != nil || n != 1 {
		t.Fatal(e)
	}
	j, c := q.choose(ctx)
	defer j.cancel()
	path, e := q.run(c, j)
	if e != nil {
		t.Fatal(e)
	}
	if !strings.Contains(filepath.Base(path), "第二节") {
		t.Fatal(path)
	}
	path2, e := q.run(c, j)
	if e != nil || path2 == path {
		t.Fatal(e)
	}
	if dest := os.Getenv("BILIGLOW_TEST_OUTPUT"); dest != "" {
		b, _ := os.ReadFile(path)
		if os.WriteFile(dest, b, 0600) != nil {
			t.Fatal()
		}
	}
}
func TestQueue(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	q.add("av1 av1", true)
	q.change("cancel", 1, false)
	if q.snapshot().Jobs[0].State != "cancelled" {
		t.Fatal()
	}
	q.change("retry", 1, false)
	if !q.jobs[0].Compat || !q.hasQueued() {
		t.Fatal()
	}
}
func TestInvalid(t *testing.T) {
	if mux(context.Background(), "go.mod", "go.mod", filepath.Join(t.TempDir(), "x")) == nil {
		t.Fatal()
	}
}
func TestPublicMetadata(t *testing.T) {
	if os.Getenv("LIVE") == "" {
		t.Skip()
	}
	v, _, e := lookup(context.Background(), "BV1xx411c7mD?p=1")
	if e != nil {
		t.Fatal(e)
	}
	var x playback
	e = query(context.Background(), fmt.Sprintf("/x/player/playurl?bvid=%s&cid=%d&qn=127&fnval=4048&fourk=1", v.Bvid, v.Pages[0].Cid), &x)
	if e != nil {
		t.Fatal(e)
	}
	t.Log(v.Bvid, len(x.Dash.Video), len(x.Dash.Audio), len(x.Durl))
	if len(x.Dash.Video) == 0 || len(x.Dash.Audio) == 0 {
		t.Fatal("missing DASH")
	}
	for _, ss := range [][]stream{x.Dash.Video, x.Dash.Audio} {
		tr := pick(ss, false)
		if mediaURL(tr.Base) == "" && mediaURL(tr.Alt) == "" {
			t.Fatal("unsupported CDN")
		}
	}
}
