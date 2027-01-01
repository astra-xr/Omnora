package main

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestPairLife(t *testing.T) {
	host, guest := http.NewServeMux(), http.NewServeMux()
	initApp(host)
	defer shutdownApp()
	routes(guest, true)
	invite = secret()
	device := secret()
	call := func(m *http.ServeMux, url string, want int) string {
		r := httptest.NewRequest("POST", "/api/"+url, nil)
		r.Header.Set("X-Session", invite)
		r.Header.Set("X-Device", device)
		w := httptest.NewRecorder()
		m.ServeHTTP(w, r)
		if w.Code != want {
			t.Fatal(url, w.Body.String())
		}
		return strings.Trim(w.Body.String(), "\"\n")
	}
	pin := call(guest, "pair", 200)
	if len(pin) != 6 || call(guest, "pair", 200) != pin || pairIssued != 1 {
		t.Fatal("poll")
	}
	pairExpires = time.Now().Add(-time.Second)
	call(host, "approve?allow=yes&code="+pin, 400)
	if active.key != "" || pending.key != "" {
		t.Fatal("expired approval")
	}
	call(guest, "pair", 200)
	for i := 0; i < 5; i++ {
		call(host, "approve?allow=yes&code=invalid", 400)
	}
	if pending.key != "" {
		t.Fatal("attempt limit")
	}
	pairIssued = 6
	call(guest, "pair", 429)
	pairWindow = time.Now().Add(-time.Second)
	call(guest, "pair", 200)
	stop()
	call(guest, "pair", 400)
}
