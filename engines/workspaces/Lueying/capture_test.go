package main

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestSession(t *testing.T) {
	mux := http.NewServeMux()
	mux.HandleFunc("POST /api/check", func(w http.ResponseWriter, r *http.Request) { send(w, true) })
	h := site("127.0.0.1:1111", mux, func(r *http.Request) bool { return r.Header.Get("X-Session") == "test" }, false)
	for _, v := range []struct {
		host, key, origin string
		status            int
	}{{"127.0.0.1:1111", "test", "", 200}, {"127.0.0.1:1111", "wrong", "", 403}, {"127.0.0.1:1111", "test", "https://example.org", 403}, {"example.org", "test", "", 403}} {
		r := httptest.NewRequest("POST", "http://"+v.host+"/api/check", strings.NewReader("{}"))
		r.Header.Set("Origin", v.origin)
		r.Header.Set("X-Session", v.key)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != v.status {
			t.Fatal(v, w.Code)
		}
	}
}
