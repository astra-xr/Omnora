package main

import (
	"context"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestAudioStagingCollisionAndCancel(t *testing.T) {
	f, err := os.Open("testdata/a.mp4")
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	out := filepath.Join(t.TempDir(), "ready.m4a")
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if stageAudio(ctx, f, out) != context.Canceled {
		t.Fatal("cancel ignored")
	}
	if _, e := os.Stat(out); !os.IsNotExist(e) {
		t.Fatal("cancelled file created")
	}
	if err = os.WriteFile(out, []byte("original"), 0600); err != nil {
		t.Fatal(err)
	}
	if stageAudio(context.Background(), f, out) == nil {
		t.Fatal("collision accepted")
	}
	if b, e := os.ReadFile(out); e != nil || string(b) != "original" {
		t.Fatal("existing file changed")
	}
}

func TestSessionEnvelope(t *testing.T) {
	s := service{token: "test", host: "localhost"}
	for _, key := range []string{"Origin", "X-Session", "Content-Type", ""} {
		r := httptest.NewRequest("POST", "http://localhost/api", strings.NewReader("{} {}"))
		r.Header.Set("Origin", "http://localhost")
		r.Header.Set("X-Session", s.token)
		r.Header.Set("Content-Type", "application/json")
		want := 400
		if key != "" {
			r.Header.Add(key, "other")
			want = 403
		}
		w := httptest.NewRecorder()
		s.api(w, r)
		if w.Code != want {
			t.Fatal(key, w.Code)
		}
	}
}
