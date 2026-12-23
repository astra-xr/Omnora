package main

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
	"strings"
	"testing"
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
