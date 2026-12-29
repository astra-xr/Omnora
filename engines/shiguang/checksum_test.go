package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestDigestStreamingAndStop(t *testing.T) {
	f := filepath.Join(t.TempDir(), "样本.bin")
	data := bytes.Repeat([]byte("file checksum"), 110000)
	if e := os.WriteFile(f, data, 0600); e != nil {
		t.Fatal(e)
	}
	sum, e := digestFile(context.Background(), f)
	if e != nil || sum != fmt.Sprintf("%x", sha256.Sum256(data)) {
		t.Fatal(e, sum)
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, e = digestFile(ctx, f); e != context.Canceled {
		t.Fatal(e)
	}
	if _, e = digestFile(context.Background(), filepath.Dir(f)); e == nil {
		t.Fatal("directory")
	}
	if os.Symlink(f, f+".link") == nil {
		if _, e = digestFile(context.Background(), f+".link"); e == nil {
			t.Fatal("followed link")
		}
	}
}

func TestManualBaselineAndDetection(t *testing.T) {
	ctx := context.Background()
	dir := t.TempDir()
	cfg := filepath.Join(dir, "settings.json")
	q := newQueue(dir, "")
	q.restore(cfg)
	path := filepath.Join(dir, "old.mp4")
	if err := os.WriteFile(path, []byte("original"), 0600); err != nil {
		t.Fatal(err)
	}
	h := record{Ref: token(), File: path, Files: []string{path}, Bytes: 8, ID: "BV1xx411c7mD?p=1", Link: "av1?p=1", Recipe: recipe{Video: "mp4"}}
	q.history = []record{h}
	if c := validateHistory(ctx, h, true); c.State != "unverified" {
		t.Fatal(c)
	}
	wrong := h
	wrong.Bytes = 9
	if q.enrollHistory(ctx, wrong)["Error"] == nil {
		t.Fatal("accepted different length")
	}
	d := q.historyAction(ctx, "enrollHistory", []string{h.Ref})
	if d["Error"] != nil {
		t.Fatal(d)
	}
	next := newQueue(dir, "")
	next.restore(cfg)
	saved := next.history[0]
	if saved.Ref == h.Ref || len(saved.Hashes) != 1 || validateHistory(ctx, saved, true).State != "verified" {
		t.Fatal(saved)
	}
	if next.enrollHistory(ctx, saved)["Error"] == nil {
		t.Fatal("replaced existing baseline")
	}
	if err := os.WriteFile(path, []byte("modified"), 0600); err != nil {
		t.Fatal(err)
	}
	if c := validateHistory(ctx, saved, false); c.State != "ready" {
		t.Fatal(c)
	}
	if c := validateHistory(ctx, saved, true); c.State != "changed" || !strings.Contains(c.Problems[0], "old.mp4") {
		t.Fatal(c)
	}
	if err := os.WriteFile(path, []byte("short"), 0600); err != nil {
		t.Fatal(err)
	}
	if saved.available() {
		t.Fatal("truncated file suppressed a new download")
	}
	if c := validateHistory(ctx, saved, false); c.State != "changed" {
		t.Fatal(c)
	}
}

func TestSameSizeSubtitleRepairKeepsEdits(t *testing.T) {
	ctx := context.Background()
	dir := t.TempDir()
	q := newQueue(dir, "")
	cfg := filepath.Join(dir, "settings.json")
	q.restore(cfg)
	q.cfg.Recipe = recipe{Video: "mp4", Sub: "srt", Template: "课程"}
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
			s = `{"body":[{"from":1,"to":2,"content":"原始字幕"}]}`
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
			t.Fatal("nothing queued")
		}
		q.execute(ctx, c, j)
		if j.State != "done" || len(q.history) != 1 || len(q.history[0].Hashes) != 2 {
			t.Fatal(j.State, j.Note, q.history)
		}
	}
	run(q)
	h := q.history[0]
	video, sub := h.File, h.Files[1]
	before, _ := os.Stat(video)
	original, e := os.ReadFile(sub)
	if e != nil {
		t.Fatal(e)
	}
	edited := bytes.ReplaceAll(original, []byte("原始"), []byte("改过"))
	if bytes.Equal(edited, original) || len(edited) != len(original) {
		t.Fatal("bad fixture")
	}
	if e = os.WriteFile(sub, edited, 0600); e != nil {
		t.Fatal(e)
	}
	if c := validateHistory(ctx, h, true); c.State != "changed" || c.Verified != 1 {
		t.Fatal(c)
	}
	if d := q.historyAction(ctx, "repairHistory", []string{h.Ref}); d["Added"] != 1 {
		t.Fatal(d)
	}
	next := newQueue(dir, "")
	next.restore(cfg)
	next.manage("resumeAll", 0)
	run(next)
	after, _ := os.Stat(video)
	fixed := next.history[0]
	if !os.SameFile(before, after) || plays != 1 || fixed.Files[1] == sub || validateHistory(ctx, fixed, true).State != "verified" {
		t.Fatal("unexpected replacement", fixed, plays)
	}
	if old, e := os.ReadFile(sub); e != nil || !bytes.Equal(old, edited) {
		t.Fatal("edited subtitle overwritten")
	}
	if newSub, e := os.ReadFile(fixed.Files[1]); e != nil || !bytes.Equal(newSub, original) {
		t.Fatal("did not repair")
	}
}

func TestLocateVerifiesContentsTwice(t *testing.T) {
	s, h, root := relocationFixture(t)
	for _, data := range []string{"movie", "sub"} {
		h.Hashes = append(h.Hashes, fmt.Sprintf("%x", sha256.Sum256([]byte(data))))
	}
	s.q.history[0] = h
	writeGroup(t, filepath.Join(root, "wrong"), "other", "sub")
	plan := makePlan(t, s, root)
	row := plan.Rows[0]
	if row.Reason != "" || !row.Content || strings.Contains(row.To, "wrong") {
		t.Fatal(row)
	}
	st, err := os.Stat(row.To)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(row.To, []byte("other"), 0600); err != nil {
		t.Fatal(err)
	}
	if err = os.Chtimes(row.To, st.ModTime(), st.ModTime()); err != nil {
		t.Fatal(err)
	}
	if result := s.applyLocations(context.Background(), plan.ID, []string{h.Ref}); result["Updated"] != nil {
		t.Fatal(result)
	}
	if makePlan(t, s, root).Rows[0].Reason == "" {
		t.Fatal("accepted wrong content")
	}
}
