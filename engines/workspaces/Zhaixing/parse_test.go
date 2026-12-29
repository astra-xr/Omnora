package main

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"strings"
	"testing"
)

func TestAddress(t *testing.T) {
	for _, s := range []string{"127.0.0.1", "10.0.0.1", "169.254.169.254", "192.168.0.1", "::1", "::ffff:127.0.0.1", "fd00::1"} {
		if public(netip.MustParseAddr(s)) {
			t.Fatal(s)
		}
	}
	if _, e := address("file:///etc/hosts"); e == nil {
		t.Fatal("scheme")
	}
	if !public(netip.MustParseAddr("1.1.1.1")) {
		t.Fatal("public")
	}
}
func TestHTML(t *testing.T) {
	d, e := parse(`<title>标题</title><article>正文<script>bad()</script><img src="../1.png"><img src="../1.png"><a href="/a.pdf">附件</a><table><tr><td>1</td><td>2</td></tr></table></article>`, "https://example.org/doc/home", "table tr")
	if e != nil || strings.Contains(d.Text, "bad") || len(d.Items) != 2 || d.Items[0].URL != "https://example.org/1.png" || d.Items[1].Kind != "附件" || d.Rows[0][1] != "2" {
		t.Fatal(d, e)
	}
	rss, e := parse(`<rss><channel><title>订阅</title><item><title>更新</title><link>https://example.org/post</link></item></channel></rss>`, "", "")
	if e != nil || len(rss.Items) != 1 || rss.Title != "订阅" {
		t.Fatal(rss, e)
	}
}

type fixture struct{}

func (fixture) RoundTrip(r *http.Request) (*http.Response, error) {
	data := "<article>正文<img src='/image.png'></article>"
	mime := "text/html"
	code := 200
	if r.URL.Path == "/image.png" {
		data = "\x89PNG\r\n\x1a\n"
		mime = "image/png"
	}
	if r.URL.Path == "/bad" {
		code = 404
	}
	return &http.Response{StatusCode: code, Header: http.Header{"Content-Type": []string{mime}}, Body: io.NopCloser(strings.NewReader(data)), Request: r}, nil
}
func TestPackage(t *testing.T) {
	old := client.Transport
	client.Transport = fixture{}
	defer func() { client.Transport = old }()
	m := http.NewServeMux()
	initApp(m)
	w := httptest.NewRecorder()
	m.ServeHTTP(w, httptest.NewRequest("POST", "/api/read", strings.NewReader(`{"URL":"https://example.org/"}`)))
	var doc result
	if json.Unmarshal(w.Body.Bytes(), &doc) != nil || doc.Text != "正文" {
		t.Fatal(w.Body.String())
	}
	doc.Items = append(doc.Items, item{URL: "https://example.org/bad"})
	payload, _ := json.Marshal(doc)
	w = httptest.NewRecorder()
	m.ServeHTTP(w, httptest.NewRequest("POST", "/api/zip", bytes.NewReader(payload)))
	if w.Header().Get("X-Failed-Items") != "1" {
		t.Fatalf("retry metadata %s", w.Header())
	}
	z, e := zip.NewReader(bytes.NewReader(w.Body.Bytes()), int64(w.Body.Len()))
	if e != nil {
		t.Fatal(e)
	}
	for name, token := range map[string]string{"index.html": "data:image/png", "report.txt": "/bad", "assets/001.png": "PNG"} {
		f, e := z.Open(name)
		if e != nil {
			t.Fatal(e)
		}
		b, _ := io.ReadAll(f)
		f.Close()
		if !strings.Contains(string(b), token) {
			t.Fatal(name)
		}
	}
}
