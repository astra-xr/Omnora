package host

import (
	"net/http/httptest"
	"strings"
	"testing"
)

func TestAPIBoundary(t *testing.T) {
	for _, body := range []string{"{}", "{} {}", "{} x", "{}       ", "{}\n"} {
		r := httptest.NewRequest("POST", "http://localhost/api/test", strings.NewReader(body))
		if DecodeJSON(httptest.NewRecorder(), r, &struct{}{}, 4) != (body == "{}" || body == "{}\n") {
			t.Fatal(body)
		}
	}
	for _, key := range []string{"Origin", "X-Session", "X-Device", "Sec-Fetch-Site", "Content-Type"} {
		r := httptest.NewRequest("POST", "http://localhost/api/test", nil)
		r.Header.Set("Origin", "http://localhost")
		r.Header.Set("Sec-Fetch-Site", "same-origin")
		if !ValidAPIHeaders(r, "http://localhost") {
			t.Fatal("valid request")
		}
		r.Header.Add(key, "a")
		r.Header.Add(key, "b")
		if ValidAPIHeaders(r, "http://localhost") {
			t.Fatal(key)
		}
	}
}
