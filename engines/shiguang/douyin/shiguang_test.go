package douyin

import (
	"bytes"
	"context"
	"encoding/binary"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const testID = "7123456789123456789"
const cdn = "https://v3-dy-o.zjcdn.com/video/"
const example = `{"item_list":[{"aweme_id":"9999999999999999999","video":{"play_addr":{"url_list":["https://x.douyinvod.com/recommended"]}}},{"aweme_id":7123456789123456789,"author":{"nickname":"作者"},"desc":"山川","video_control":{"allow_download":true},"video":{"has_watermark":true,"width":540,"height":960,"download_addr":{"url_list":["https://v3-dy-o.zjcdn.com/video/logo"]},"play_addr":{"url_list":["https://v3-dy-o.zjcdn.com/video/logo","https://v3-dy-o.zjcdn.com/video/low","https://aweme.snssdk.com/aweme/v1/playwm/?video_id=vv"]},"bit_rate":[{"format":"dash","play_addr":{"url_list":["https://v3-dy-o.zjcdn.com/video/split"]}},{"is_h265":1,"bit_rate":640000,"play_addr":{"width":1080,"height":1920,"url_list":["https://v3-dy-o.zjcdn.com/video/high"]}},{"is_h265":0,"bit_rate":500000,"play_addr":{"width":720,"height":1280,"url_list":["https://v3-dy-o.zjcdn.com/video/avc"]}}]}}]}`

func TestInputAndDeduplication(t *testing.T) {
	raw := "复制打开抖音 https://v.douyin.com/-aB_b9/?tracking=1， https://www.douyin.com/user/xyz?modal_id=" + testID + " " + desktop(testID) + " " + share(testID)
	in := extractInputs(raw)
	if len(in) != 2 || in[0].URL != "https://v.douyin.com/-aB_b9/" || in[1].ID != testID {
		t.Fatal(in)
	}
}
func TestDomainBoundary(t *testing.T) {
	for _, s := range []string{"https://douyin.com.example.org/video/" + testID, "http://127.0.0.1/video/" + testID, "https://user@douyin.com/video/" + testID, "https://v.douyin.com:8443/abcd", "https://www.douyin.com/user/abcd"} {
		if len(extractInputs(s)) != 0 {
			t.Error(s)
		}
	}
}
func TestWatermarkAndCDNChecks(t *testing.T) {
	for _, s := range []string{cdn + "clip?wm=1", cdn + "clip?watermark=true", cdn + "clip?watermark=0&watermark=1", cdn + "clip?mime_type=audio_mp4", cdn + "a.m3u8", cdn + "video.m4s", "https://www.douyin.com/aweme/v1/playwm/?video_id=vv", "https://zjcdn.com.example.org/other", "file:///tmp/test"} {
		if cleanMedia(s) != "" {
			t.Error(s)
		}
	}
	if cleanMedia(cdn+"v?wm=0") == "" {
		t.Error("unmarked playback rejected")
	}
}
func TestVideoSelection(t *testing.T) {
	c := parseDetail([]byte(example), testID)
	if c.Title != "山川" || c.Author != "作者" || len(c.Sources) != 3 || c.Sources[0].URL != cdn+"high" || c.Sources[1].Codec != "H.264" || c.Sources[2].URL != cdn+"low" {
		t.Fatalf("%+v", c)
	}
}
func TestNoWrongVideo(t *testing.T) {
	if c := parseDetail([]byte(example), "7123456789123456790"); len(c.Sources) != 0 {
		t.Fatal(c)
	}
}
func TestSourceRestrictions(t *testing.T) {
	if c := parseDetail([]byte(`{"aweme_id":"`+testID+`","images":[{}]}`), testID); c.restriction() != errGallery {
		t.Fatal(c)
	}
	if c := parseDetail([]byte(`{"aweme_id":"`+testID+`","video":{"has_watermark":true,"play_addr":{"url_list":["`+cdn+`a"]}}}`), testID); !c.Marked || len(c.Sources) != 0 {
		t.Fatal(c)
	}
}
func TestEmbeddedAndEncodedPages(t *testing.T) {
	for _, h := range []string{`<script>window._ROUTER_DATA = ` + example + `;</script>`, `<script id="RENDER_DATA" type="application/json">` + url.PathEscape(example) + `</script>`} {
		if c := parsePage([]byte(h), testID); len(c.Sources) != 3 {
			t.Fatal(c)
		}
	}
}
func TestWindowsAndUTF8Filename(t *testing.T) {
	dir := t.TempDir()
	name := basename(dir, testID, clip{Title: "..<>:*?\"/\\| \x00" + strings.Repeat("春山🚀", 120)})
	if len(name) > 225 || strings.ContainsAny(name, "<>:*?\"/\\|") || !strings.Contains(name, testID) {
		t.Fatal(name)
	}
	tmp := filepath.Join(dir, "temp")
	if e := os.WriteFile(tmp, []byte("new file"), 0600); e != nil {
		t.Fatal(e)
	}
	one := filepath.Join(dir, name+".mp4")
	if e := os.WriteFile(one, []byte("previous"), 0600); e != nil {
		t.Fatal(e)
	}
	second, e := commitFile(tmp, dir, name)
	if e != nil || one == second {
		t.Fatal(e)
	}
	data, _ := os.ReadFile(one)
	if string(data) != "previous" {
		t.Fatal("overwritten")
	}
}
func box(kind string, body []byte) []byte {
	b := make([]byte, 8)
	binary.BigEndian.PutUint32(b, uint32(len(body)+8))
	copy(b[4:], kind)
	return append(b, body...)
}
func skeleton(track string) []byte {
	h := box("hdlr", append(make([]byte, 8), []byte(track)...))
	b := box("ftyp", []byte("mp42abcd"))
	b = append(b, box("moov", box("trak", box("mdia", h)))...)
	return append(b, box("mdat", make([]byte, 147))...)
}
func TestContainerChecks(t *testing.T) {
	good := skeleton("vide")
	for i, b := range [][]byte{good, skeleton("soun"), good[:len(good)-1], []byte("<html>login</html>"), append(good, 0), {0, 0, 0, 1, 'f', 't', 'y', 'p'}} {
		f, e := os.CreateTemp(t.TempDir(), "media")
		if e != nil {
			t.Fatal(e)
		}
		f.Write(b)
		e = verifyMP4(f, int64(len(b)))
		f.Close()
		if (e == nil) != (i == 0) {
			t.Fatal(i, e)
		}
	}
}

type mockTransport func(*http.Request) (*http.Response, error)

func (m mockTransport) RoundTrip(r *http.Request) (*http.Response, error) { return m(r) }
func useMock(t *testing.T, fn mockTransport) {
	orig := transport
	transport = fn
	t.Cleanup(func() { transport = orig })
}
func response(r *http.Request, code int, data []byte) *http.Response {
	return &http.Response{StatusCode: code, Request: r, Header: http.Header{}, ContentLength: int64(len(data)), Body: io.NopCloser(bytes.NewReader(data))}
}
func TestShortLink(t *testing.T) {
	useMock(t, func(r *http.Request) (*http.Response, error) {
		res := response(r, 302, nil)
		res.Header.Set("Location", share(testID)+"?a=1")
		return res, nil
	})
	id, _ := fetchPage(context.Background(), "https://v.douyin.com/demo/")
	if id != testID {
		t.Fatal(id)
	}
}
func TestRejectPartialAndRedirect(t *testing.T) {
	dir := t.TempDir()
	useMock(t, func(r *http.Request) (*http.Response, error) {
		if r.URL.Hostname() != "v3-dy-o.zjcdn.com" {
			t.Fatal("untrusted redirect")
		}
		switch r.URL.Path {
		case "/video/partial":
			res := response(r, 206, skeleton("vide"))
			res.Header.Set("Content-Range", "bytes 0-10/100")
			return res, nil
		case "/video/other":
			res := response(r, 302, nil)
			res.Header.Set("Location", "https://example.org/other")
			return res, nil
		}
		return response(r, 200, []byte("<html>error</html>")), nil
	})
	for _, suffix := range []string{"partial", "other", "html"} {
		_, e := fetchMovie(context.Background(), candidate{URL: cdn + suffix}, dir, "bad", "", func(int64, int64, float64) {})
		if e == nil {
			t.Error(suffix)
		}
	}
	if files, _ := os.ReadDir(dir); len(files) != 0 {
		t.Fatal(files)
	}
}
func TestQueueToFile(t *testing.T) {
	useMock(t, func(r *http.Request) (*http.Response, error) {
		switch r.URL.Hostname() {
		case "www.iesdouyin.com":
			return response(r, 200, []byte("window._ROUTER_DATA = "+strings.Replace(example, "allow_download\":true", "allow_download\":false", 1)+";")), nil
		case "v3-dy-o.zjcdn.com":
			if r.URL.Path != "/video/avc" {
				return nil, fmt.Errorf("wrong quality")
			}
			return response(r, 200, skeleton("vide")), nil
		}
		return nil, fmt.Errorf("unexpected URL")
	})

	dir := t.TempDir()
	tr := transfer{progress: func(int64, int64, string) {}}
	path, e := tr.run(context.Background(), input{desktop(testID), testID}, dir, true)
	b, err := os.ReadFile(path)
	if e != nil || err != nil || !bytes.Equal(b, skeleton("vide")) {
		t.Fatal(e, err)
	}
}
func TestPlaybackIndependentOfSaveButton(t *testing.T) {
	for _, flag := range []string{`"video_control":{"allow_download":false}`, `"aweme_control":{"can_download":false}`, `"prevent_download":true`, `"awemeControl":{"canDownload":0},"videoControl":{"allowDownload":false},"preventDownload":true`} {
		data := strings.Replace(example, `"video_control":{"allow_download":true}`, flag, 1)
		c := parseDetail([]byte(data), testID)
		if c.restriction() != nil || len(c.Sources) != 3 || c.Sources[0].URL != cdn+"high" {
			t.Fatal(flag, c)
		}
	}
}
func TestNoDownloadAddressWithPlaybackVariants(t *testing.T) {
	data := `{"aweme_id":"` + testID + `","video_control":{"allow_download":false},"video":{"has_watermark":true,"bit_rate":[{"format":"mp4","play_addr":{"url_list":["` + cdn + `good"]}},{"is_watermark":true,"play_addr":{"url_list":["` + cdn + `bad"]}}]}}`
	c := parseDetail([]byte(data), testID)
	if len(c.Sources) != 1 || c.Sources[0].URL != cdn+"good" {
		t.Fatal(c)
	}
}
func TestVisibilityAndEncryption(t *testing.T) {
	for _, status := range []string{`"is_private":true`, `"is_delete":true`} {
		data := strings.Replace(example, `"video_control"`, `"status":{`+status+`},"video_control"`, 1)
		if c := parseDetail([]byte(data), testID); c.restriction() != errUnavailable || len(c.Sources) != 0 {
			t.Fatal(c)
		}
	}
	data := strings.Replace(example, `"has_watermark":true`, `"is_drm":false,"is_encrypted":true`, 1)
	if c := parseDetail([]byte(data), testID); len(c.Sources) != 0 {
		t.Fatal(c)
	}
}
