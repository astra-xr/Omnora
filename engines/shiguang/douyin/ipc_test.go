package douyin

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"image"
	"image/jpeg"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
)

func TestSessionImport(t *testing.T) {
	path := filepath.Join(t.TempDir(), "分享.txt")
	var f finder
	for _, c := range []struct {
		text  string
		valid bool
	}{
		{"\ufeff复制 " + desktop(testID) + "?token=private\n" + desktop(testID), true},
		{"https://example.org", false}, {strings.Repeat("字", 50001), false}, {"\xff" + desktop(testID), false},
	} {
		if err := os.WriteFile(path, []byte(c.text), 0600); err != nil {
			t.Fatal(err)
		}
		d, err := handle(&f, command{Op: "import", Path: path})
		if (err == nil) != c.valid {
			t.Fatalf("import %v", err)
		}
		if c.valid {
			list := d["links"].([]input)
			if len(list) != 1 || list[0].URL != desktop(testID) {
				t.Fatal(list)
			}
		}
	}
}

func TestBatchLinkBoundaries(t *testing.T) {
	path := filepath.Join(t.TempDir(), "批量.txt")
	short := "https://v.iesdouyin.com/-aB_9/"
	var f finder
	for _, sep := range []string{",", ";", "|", "\u3000", "\u00a0", "\u2028", "\r\n", "，"} {
		text := desktop(testID) + sep + short + "?tracking=1" + sep + share(testID)
		if err := os.WriteFile(path, []byte("\ufeff"+text), 0600); err != nil {
			t.Fatal(err)
		}
		for _, cmd := range []command{{Op: "parse", Text: text}, {Op: "import", Path: path}} {
			result, err := handle(&f, cmd)
			if err != nil {
				t.Errorf("%s separator %q: %v", cmd.Op, sep, err)
				continue
			}
			got := result["links"].([]input)
			if len(got) != 2 || got[0].URL != desktop(testID) || got[1].URL != short {
				t.Errorf("%s separator %q: %v", cmd.Op, sep, got)
			}
		}
	}
}

func TestNoTruncatedShortLink(t *testing.T) {
	const host = "https://v.douyin.com/"
	for _, path := range []string{strings.Repeat("a", 97), "abc.def/", "abc/extra", "ab%2Fcd", "ab%20cd"} {
		if got := extractInputs(host + path); len(got) != 0 {
			t.Errorf("unexpected shortened address: %v", got)
		}
	}
	for _, code := range []string{"a_", strings.Repeat("a", 96)} {
		got := extractInputs(host + code + "?ref=https://v.douyin.com/other/")
		if len(got) != 1 || got[0].URL != host+code+"/" {
			t.Errorf("valid link changed: %v", got)
		}
	}
}

func TestThumbnailBoundary(t *testing.T) {
	var data bytes.Buffer
	if err := jpeg.Encode(&data, image.NewRGBA(image.Rect(0, 0, 200, 300)), nil); err != nil {
		t.Fatal(err)
	}
	calls := 0
	useMock(t, func(r *http.Request) (*http.Response, error) {
		calls++
		if r.Header.Get("Cookie") != "" || r.Header.Get("Authorization") != "" {
			t.Fatal("credentials")
		}
		return response(r, 200, data.Bytes()), nil
	})
	if thumbnail(context.Background(), "https://example.com/image.jpg") != "" || calls != 0 {
		t.Fatal("unexpected request")
	}
	if !strings.HasPrefix(thumbnail(context.Background(), "https://pic.douyinpic.com/image.jpg"), "data:image/jpeg;base64,") || calls != 1 {
		t.Fatal("cover")
	}
}

func TestLastPageCoversAndStop(t *testing.T) {
	var data bytes.Buffer
	if err := jpeg.Encode(&data, image.NewRGBA(image.Rect(0, 0, 8, 8)), nil); err != nil {
		t.Fatal(err)
	}
	useMock(t, func(r *http.Request) (*http.Response, error) {
		return response(r, 200, data.Bytes()), nil
	})
	f := finder{state: results{Seq: 1, Live: true}}
	for i := 0; i < searchLimit-1; i++ {
		f.merge(1, []hit{{ID: strconv.Itoa(123456780 + i)}}, "")
	}
	f.merge(1, []hit{{ID: testID, Cover: "https://pic.douyinpic.com/last.jpg"}}, "")
	// The search window closes before the next session tick at the limit.
	f.state.Live = false
	out := make(chan dict, 1)
	pool := newCovers(out)
	defer func() { pool.stop() }()
	pool.sync(f.snapshot())
	select {
	case cover := <-out:
		if cover["id"] != testID || cover["seq"] != 1 {
			t.Fatal(cover)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("missing last page thumbnail")
	}
	f.stop()
	pool.sync(f.snapshot())
	if pool.ctx.Err() == nil {
		t.Fatal("cover requests still active after stop")
	}
	stopped := newCovers(out)
	defer func() { stopped.stop() }()
	stopped.sync(f.snapshot())
	if len(stopped.seen) != 0 {
		t.Fatal("explicit stop restarted cover requests")
	}
}

func TestDownloadWire(t *testing.T) {
	out := t.TempDir()
	req := request{Tool: "network.douyin", Protocol: 1, Output: out, Commit: strings.Repeat("a", 32), Cancel: filepath.Join(out, "cancel")}
	req.Params.Link = desktop(testID)
	active := false
	calls := 0
	useMock(t, func(r *http.Request) (*http.Response, error) {
		calls++
		if !active || r.Header.Get("Cookie") != "" || r.Header.Get("Authorization") != "" {
			t.Fatal("unexpected request")
		}
		if r.URL.Hostname() == "www.iesdouyin.com" {
			return response(r, 200, []byte("window._ROUTER_DATA = "+example+";")), nil
		}
		if r.URL.String() != cdn+"high" {
			t.Fatal(r.URL)
		}
		return response(r, 200, skeleton("vide")), nil
	})
	invoke := func(code int, event string) {
		t.Helper()
		raw, _ := json.Marshal(req)
		var buf bytes.Buffer
		rc := runDownload(bytes.NewReader(raw), &buf)
		if rc != code {
			t.Fatal(rc, buf.String())
		}
		lines := bytes.Split(bytes.TrimSpace(buf.Bytes()), []byte("\n"))
		var result dict
		if json.Unmarshal(lines[len(lines)-1], &result) != nil || result["event"] != event || result["protocol_version"] != float64(1) {
			t.Fatal(buf.String())
		}
		if code == 0 && (len(lines) < 3 || result["mediaID"] != testID || result["quality"] == "") {
			t.Fatal(buf.String())
		}
	}
	if err := os.WriteFile(req.Cancel, nil, 0600); err != nil {
		t.Fatal(err)
	}
	invoke(2, "cancelled")
	req.Cancel = filepath.Join(out, "new-cancel")
	req.Saved = []string{testID}
	invoke(1, "error")
	req.Saved = nil
	if calls != 0 {
		t.Fatal("unexpected access")
	}
	active = true
	invoke(0, "result")
	active = false
	invoke(1, "error")
	dst := filepath.Join(out, "Omnora-"+req.Commit)
	files, _ := filepath.Glob(filepath.Join(dst, "*.mp4"))
	if len(files) != 1 {
		t.Fatal(files)
	}
	payload, err := os.ReadFile(files[0])
	if err != nil || !bytes.Equal(payload, skeleton("vide")) {
		t.Fatal("result changed")
	}
	if _, err = os.Stat(filepath.Join(dst, ".omnora-commit.json")); err != nil {
		t.Fatal(err)
	}
}

func TestWebPCover(t *testing.T) {
	sample, err := base64.StdEncoding.DecodeString("UklGRhwAAABXRUJQVlA4TA8AAAAvB8ABAAcQ0f/+ByKi/wEA")
	if err != nil {
		t.Fatal(err)
	}
	useMock(t, func(r *http.Request) (*http.Response, error) {
		return response(r, 200, sample), nil
	})
	if !strings.HasPrefix(thumbnail(context.Background(), "https://pic.douyinpic.com/cover.webp"), "data:image/jpeg;base64,") {
		t.Fatal("WebP cover")
	}
}
