package main

import (
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

func TestShareLimit(t *testing.T) {
	for _, s := range []string{"-1", "1.5", "9999", "abc"} {
		if _, err := shareLimit(s); err == nil {
			t.Fatal(s)
		}
	}
	for _, s := range []string{"", "0", "1", "720"} {
		if _, err := shareLimit(s); err != nil {
			t.Fatal(err)
		}
	}
}
func TestDeadline(t *testing.T) {
	mux := http.NewServeMux()
	old := ips
	initApp(mux)
	defer func() { shutdownApp(); ips = old }()
	ips = []string{"127.0.0.1"}
	call := func(route string, code int) {
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, httptest.NewRequest("POST", "/api/"+route, nil))
		if w.Code != code {
			t.Fatal(route, w.Body.String())
		}
	}
	call("share?ip=127.0.0.1&minutes=5", 200)
	mu.Lock()
	first := invite
	fp := info["fp"]
	mu.Unlock()
	call("extend?session=wrong", 400)
	call("extend?session="+fp, 200)
	mu.Lock()
	ms := remainingLocked()
	mu.Unlock()
	if ms < 1190000 || ms > 1200000 {
		t.Fatal(ms)
	}
	call("stop", 200)
	call("share?ip=127.0.0.1&minutes=1", 200)
	stopSession(first)
	mu.Lock()
	if lan == nil {
		mu.Unlock()
		t.Fatal("old timer closed the new share")
	}
	message = "test"
	scheduleLocked(time.Now().Add(35 * time.Millisecond))
	mu.Unlock()
	until := time.Now().Add(3 * time.Second)
	for {
		mu.Lock()
		ok := lan == nil && invite == "" && timedOut && message == "" && remainingLocked() == -1
		mu.Unlock()
		if ok {
			break
		}
		if time.Now().After(until) {
			t.Fatal("share did not expire")
		}
		time.Sleep(5 * time.Millisecond)
	}
	call("extend?session="+fp, 400)
}
