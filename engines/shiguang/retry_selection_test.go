package main

import (
	"encoding/json"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
)

func TestRetrySelectionAPI(t *testing.T) {
	dir := t.TempDir()
	q := newQueue(dir, "")
	cfg := filepath.Join(dir, "settings.json")
	q.restore(cfg)
	if n, e := q.add("av1 av2 av3 av4", true); n != 4 || e != nil {
		t.Fatal(n, e)
	}
	q.jobs[0].State = "failed"
	q.jobs[1].State = "partial"
	q.jobs[2].State = "failed"
	q.jobs[3].State = "paused"
	q.jobs[1].Files = []string{filepath.Join(dir, "saved.mp4")}
	q.cfg.Recipe.Video = "mkv"
	srv := service{host: "localhost", token: "test", q: q}
	post := func(body string) view {
		t.Helper()
		req := httptest.NewRequest("POST", "http://localhost/api", strings.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Origin", "http://localhost")
		req.Header.Set("X-Session", "test")
		w := httptest.NewRecorder()
		srv.handler().ServeHTTP(w, req)
		var v view
		if e := json.Unmarshal(w.Body.Bytes(), &v); e != nil || w.Code != 200 {
			t.Fatal(e, w.Code)
		}
		return v
	}
	for _, keys := range []string{"null", "[]", "[0,1]", "[-1]", "[1,1]"} {
		v := post(`{"Op":"retrySelected","Keys":` + keys + "}")
		if v.Error == "" || q.jobs[0].State != "failed" {
			t.Fatal(v)
		}
	}
	v := post(`{"Op":"retrySelected","Keys":[2,3,4,999]}`)
	if v.Error != "" || v.Added != 2 || v.Retry == nil || v.Retry.Changed != 2 {
		t.Fatal(v)
	}
	if q.jobs[0].State != "failed" || q.jobs[3].State != "paused" || !q.jobs[1].Repair || len(q.jobs[1].Files) != 1 || q.jobs[2].Recipe.Video != "mp4" || !q.jobs[2].Compat {
		t.Fatal(q.snapshot())
	}
	if v = post(`{"Op":"retrySelected","Keys":[2,3]}`); v.Added != 0 || v.Retry.Changed != 2 {
		t.Fatal(v)
	}
	restored := newQueue(dir, "")
	restored.restore(cfg)
	if len(restored.jobs) != 4 || !restored.jobs[1].Repair || restored.jobs[0].State != "failed" || restored.jobs[2].State != "paused" {
		t.Fatal(restored.snapshot())
	}
}

func TestRetrySelectionProtectsRepair(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	q.add("av1 av2 av3 av4", true)
	for _, j := range q.jobs {
		j.State = "failed"
		j.ID = "BV1xx411c7mD?p=1"
	}
	q.jobs[1].State = "partial"
	q.jobs[2].Compat = false
	q.jobs[3].Recipe.Audio = "mp3"
	if report, e := q.retrySelected([]int{1}); e != nil || report.Duplicates != 1 || report.Queued != 0 || q.jobs[1].State != "partial" {
		t.Fatal(report, e)
	}
	if report, e := q.retrySelected([]int{1, 2, 3, 4}); e != nil || report.Duplicates != 1 || report.Queued != 3 || !q.jobs[1].Repair || q.jobs[0].State != "failed" {
		t.Fatal(report, e)
	}
}

func TestRetrySelectionMissingOutput(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	q.add("av1 av2", false)
	q.jobs[0].State = "done"
	q.jobs[0].File = "missing.mp4"
	q.jobs[1].State = "failed"
	q.jobs[1].ID = q.jobs[0].ID
	if report, e := q.retrySelected([]int{2}); e != nil || report.Queued != 1 {
		t.Fatal(report, e)
	}
}

func TestNoAccidentalAllAction(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	q.add("av1", false)
	for _, op := range []string{"cancel", "pause", "resume", "retry"} {
		if e := q.manage(op, 0); e == nil || q.jobs[0].State != "queued" {
			t.Fatal(op)
		}
	}
	if _, e := q.retrySelected(make([]int, 201)); e == nil {
		t.Fatal("oversized selection")
	}
}
