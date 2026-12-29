package main

import (
	"context"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestLocalHistoryStates(t *testing.T) {
	dir := t.TempDir()
	one := filepath.Join(dir, "课程.mp4")
	two := filepath.Join(dir, "课程.sub.srt")
	h := record{File: one, Files: []string{one, two}}
	verify := func(state string, found int) {
		t.Helper()
		c := checkRecord(h)
		if c.State != state || c.Found != found || c.Total != 2 {
			t.Fatal(c)
		}
	}
	verify("missing", 0)
	if err := os.WriteFile(one, []byte("movie"), 0600); err != nil {
		t.Fatal(err)
	}
	verify("partial", 1)
	if err := os.WriteFile(two, nil, 0600); err != nil {
		t.Fatal(err)
	}
	verify("partial", 1)
	if err := os.WriteFile(two, []byte("subtitles"), 0600); err != nil {
		t.Fatal(err)
	}
	verify("ready", 2)
	h.Note = "无公开弹幕"
	verify("partial", 2)
	h.Note = ""
	h.Files[1] = filepath.Join(dir, "other", "subtitle.srt")
	verify("blocked", 1)
	h.File = filepath.Join(dir, "not-connected", "t.mp4")
	h.Files = nil
	if c := checkRecord(h); c.State != "blocked" {
		t.Fatal(c)
	}
	if _, err := os.Stat(filepath.Dir(h.File)); !os.IsNotExist(err) {
		t.Fatal("inspection created a directory")
	}
}

func TestHistoryRepairAfterCleanup(t *testing.T) {
	ctx := context.Background()
	dir := t.TempDir()
	cfg := filepath.Join(dir, "settings.json")
	q := newQueue(dir, "")
	q.restore(cfg)
	q.cfg.Recipe = recipe{Video: "mp4", Sub: "srt", Template: "{UP主}/课程"}
	if _, e := q.add("https://b23.tv/abc", false); e != nil {
		t.Fatal(e)
	}
	plays := 0
	stub(t, func(req *http.Request) (*http.Response, error) {
		var s string
		switch req.URL.Path {
		case "/x/player/v2":
			s = `{"code":0,"data":{"subtitle":{"subtitles":[{"subtitle_url":"https://i0.hdslb.com/test.json"}]}}}`
		case "/test.json":
			s = `{"body":[{"from":1,"to":2,"content":"补齐完成"}]}`
		default:
			if req.URL.Path == "/x/player/playurl" {
				plays++
			}
			return fake{}.RoundTrip(req)
		}
		return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(s))}, nil
	})
	run := func(q *queue) {
		t.Helper()
		j, c := q.choose(ctx)
		if j == nil {
			t.Fatal("empty queue")
		}
		q.execute(ctx, c, j)
		if j.State != "done" || len(j.Files) != 2 || len(q.history) != 1 {
			t.Fatal(j.State, j.Note, j.Files, len(q.history))
		}
	}
	run(q)
	first := q.history[0]
	media, sub := first.File, first.Files[1]
	info, e := os.Stat(media)
	if e != nil {
		t.Fatal(e)
	}
	if err := os.Remove(sub); err != nil {
		t.Fatal(err)
	}
	if err := q.change("clearDone", 0, false); err != nil {
		t.Fatal(err)
	}
	other := newQueue(t.TempDir(), "")
	other.restore(cfg)
	refs := []string{first.Ref}
	if d := other.historyAction(ctx, "repairHistory", refs); d["Added"] != 1 {
		t.Fatal(d)
	}
	if d := other.historyAction(ctx, "repairHistory", refs); d["Added"] != 0 {
		t.Fatal(d)
	}
	// Simulate a second restart before execution.
	next := newQueue(t.TempDir(), "")
	next.restore(cfg)
	if err := next.manage("resumeAll", 0); err != nil {
		t.Fatal(err)
	}
	run(next)
	now, e := os.Stat(media)
	if e != nil || !os.SameFile(info, now) || plays != 1 {
		t.Fatal("media was redownloaded or replaced", e, plays)
	}
	if data, e := os.ReadFile(sub); e != nil || !strings.Contains(string(data), "补齐完成") {
		t.Fatal(e)
	}
	if next.history[0].Ref == first.Ref || checkRecord(next.history[0]).State != "ready" {
		t.Fatal("record not updated")
	}
	if d := next.historyAction(ctx, "repairHistory", refs); d["Added"] != 0 {
		t.Fatal("stale reference", d)
	}
	for _, p := range []string{media, sub} {
		if err := os.Remove(p); err != nil {
			t.Fatal(err)
		}
	}
	refs = []string{next.history[0].Ref}
	if d := next.historyAction(ctx, "repairHistory", refs); d["Added"] != 1 || len(next.jobs) != 1 {
		t.Fatal(d)
	}
	run(next)
	if next.history[0].File != media || plays != 2 {
		t.Fatal(next.history, plays)
	}
}

func TestHistoryRepairGuards(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	ctx := context.Background()
	h := record{Ref: token(), File: filepath.Join(q.dir, "A.json"), ID: "BV1xx411c7mD?p=1", Link: "av1?p=1", Recipe: recipe{Meta: "json"}}
	q.history = []record{h}
	for _, refs := range [][]string{nil, {"../file"}, {h.Ref, h.Ref}, make([]string, 201)} {
		if d := q.historyAction(ctx, "repairHistory", refs); d["Error"] == nil {
			t.Fatal(d)
		}
	}
	if e := os.WriteFile(h.File, []byte("{}"), 0600); e != nil {
		t.Fatal(e)
	}
	if d := q.historyAction(ctx, "repairHistory", []string{h.Ref}); d["Added"] != 0 {
		t.Fatal(d)
	}
	if e := os.Remove(h.File); e != nil {
		t.Fatal(e)
	}
	q.jobs = make([]*job, batchLimit)
	for i := range q.jobs {
		q.jobs[i] = &job{Key: i + 1, State: "paused"}
	}
	if d := q.historyAction(ctx, "repairHistory", []string{h.Ref}); d["Added"] != 0 || len(d["Skipped"].(map[string]string)) != 1 {
		t.Fatal(d)
	}
	q.jobs = nil
	q.history = nil
	if d := q.enqueueHistory([]string{h.Ref}, map[string]fileCheck{h.Ref: {State: "missing"}}); d["Added"] != 0 {
		t.Fatal("stale request", d)
	}
}

func TestHistoryLegacyAndEmptyCollision(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	cfg := filepath.Join(q.dir, "settings.json")
	q.restore(cfg)
	out := filepath.Join(q.dir, "课程.json")
	if err := os.WriteFile(out, nil, 0600); err != nil {
		t.Fatal(err)
	}
	q.history = []record{{File: out, ID: "BV1xx411c7mD?p=1", Link: "av1?p=1", Recipe: recipe{Meta: "json", Template: "folder/title"}}}
	q.save()
	other := newQueue(t.TempDir(), "")
	other.restore(cfg)
	h := other.history[0]
	if !validToken(h.Ref) {
		t.Fatal(h)
	}
	ctx := context.Background()
	stub(t, fake{}.RoundTrip)
	if d := other.historyAction(ctx, "repairHistory", []string{h.Ref}); d["Added"] != 1 {
		t.Fatal(d)
	}
	j, c := other.choose(ctx)
	other.execute(ctx, c, j)
	if j.State != "done" || other.history[0].File != filepath.Join(q.dir, "课程 (2).json") || len(other.history) != 1 {
		t.Fatal(j.State, j.Note, other.history)
	}
	if info, e := os.Stat(out); e != nil || info.Size() != 0 {
		t.Fatal("clobbered original")
	}
}

func TestManifestCannotReplaceMissingMetadata(t *testing.T) {
	dir := t.TempDir()
	f := filepath.Join(dir, "lesson.omnora.json")
	if e := os.WriteFile(f, []byte("{}"), 0600); e != nil {
		t.Fatal(e)
	}
	r, old := remaining(&job{Repair: true, Dir: dir, Files: []string{f}, Recipe: recipe{Meta: "json", Workflow: "handoff"}})
	if r.Meta != "json" || len(old.paths) != 0 {
		t.Fatal("manifest counted as metadata")
	}
}
