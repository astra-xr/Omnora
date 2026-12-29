package main

import (
	"context"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func relocationFixture(t *testing.T) (*service, record, string) {
	t.Helper()
	dir := t.TempDir()
	q := newQueue(dir, "")
	q.restore(filepath.Join(dir, "settings.json"))
	root := filepath.Join(dir, "新位置")
	base := filepath.Join(dir, "旧位置", "第一讲")
	h := record{Ref: token(), File: base + ".mp4", Files: []string{base + ".mp4", base + ".sub.srt"}, Sizes: []int64{5, 3}, Bytes: 8, ID: "BV1xx411c7mD?p=1", Link: "av1?p=1", Recipe: recipe{Video: "mp4", Sub: "srt"}}
	q.history = []record{h}
	q.jobs = []*job{{State: "done", Key: 1, Token: token(), Dir: dir, File: filepath.Join("旧位置", "第一讲.mp4"), ID: h.ID, Link: h.Link, Files: h.Files, Recipe: h.Recipe}}
	q.next = 1
	q.save()
	writeGroup(t, filepath.Join(root, "课程"), "movie", "sub")
	return &service{q: q}, h, root
}
func writeGroup(t *testing.T, dir, movie, subtitle string) {
	t.Helper()
	if e := os.MkdirAll(dir, 0700); e != nil {
		t.Fatal(e)
	}
	for ext, data := range map[string]string{".mp4": movie, ".sub.srt": subtitle} {
		if e := os.WriteFile(filepath.Join(dir, "第一讲"+ext), []byte(data), 0600); e != nil {
			t.Fatal(e)
		}
	}
}
func makePlan(t *testing.T, s *service, root string) *movePlan {
	t.Helper()
	p, e := scanLocations(context.Background(), root, s.q.history)
	if e != nil {
		t.Fatal(e)
	}
	s.locations.Store(p)
	return p
}
func TestLocateAfterMove(t *testing.T) {
	s, h, root := relocationFixture(t)
	p := makePlan(t, s, root)
	if p.Rows[0].Reason != "" || s.q.history[0].File != h.File {
		t.Fatal(p.Rows[0])
	}
	before, _ := os.Stat(p.Rows[0].To)
	d := s.applyLocations(context.Background(), p.ID, []string{h.Ref})
	if d["Updated"] != 1 {
		t.Fatal(d)
	}
	q := newQueue(s.q.dir, "")
	q.restore(filepath.Join(q.dir, "settings.json"))
	now := q.history[0]
	if now.Ref == h.Ref || now.File != p.Rows[0].To || filepath.Join(q.jobs[0].Dir, q.jobs[0].File) != now.File || q.jobs[0].Files[1] != now.Files[1] || !q.historyHit(h.ID, h.Recipe, h.Compat) {
		t.Fatal(now)
	}
	after, e := os.Stat(now.File)
	if e != nil || !os.SameFile(before, after) {
		t.Fatal("media changed")
	}
	if s.applyLocations(context.Background(), p.ID, []string{h.Ref})["Error"] == nil {
		t.Fatal("replayed plan")
	}
	if e = os.Remove(now.Files[1]); e != nil {
		t.Fatal(e)
	}
	if q.historyAction(context.Background(), "repairHistory", []string{now.Ref})["Added"] != 1 || !q.jobs[0].Repair || len(q.jobs) != 1 {
		t.Fatal("repair did not reuse job")
	}
	_, old := remaining(q.jobs[0])
	if old.video != now.File {
		t.Fatal(old)
	}
}
func TestLocateAmbiguityAndLegacy(t *testing.T) {
	s, _, root := relocationFixture(t)
	writeGroup(t, filepath.Join(root, "课程"), "mov", "abcde")
	if makePlan(t, s, root).Rows[0].Reason == "" {
		t.Fatal("individual sizes differ")
	}
	s.q.history[0].Sizes = nil
	if makePlan(t, s, root).Rows[0].Reason != "" {
		t.Fatal("legacy total-size check")
	}
	writeGroup(t, filepath.Join(root, "另一份"), "movie", "sub")
	if makePlan(t, s, root).Rows[0].Reason == "" {
		t.Fatal("ambiguous files")
	}
	if err := os.Remove(filepath.Join(root, "课程", "第一讲.sub.srt")); err != nil {
		t.Fatal(err)
	}
	if makePlan(t, s, filepath.Join(root, "课程")).Rows[0].Reason == "" {
		t.Fatal("incomplete group")
	}
	dup := s.q.history[0]
	dup.Ref = token()
	s.q.history = append(s.q.history, dup)
	for _, r := range makePlan(t, s, root).Rows {
		if r.Reason == "" {
			t.Fatal("shared target")
		}
	}
}
func TestLocateRefusesChanges(t *testing.T) {
	for _, mode := range []string{"changed", "original", "active", "stale", "expired", "storage", "badref"} {
		t.Run(mode, func(t *testing.T) {
			s, h, root := relocationFixture(t)
			p := makePlan(t, s, root)
			refs := []string{h.Ref}
			switch mode {
			case "changed":
				writeGroup(t, filepath.Join(root, "课程"), "new source", "sub")
			case "original":
				writeGroup(t, filepath.Dir(h.File), "movie", "sub")
			case "active":
				s.q.jobs[0].State = "paused"
			case "stale":
				s.q.history[0].Ref = token()
			case "expired":
				p.created = time.Now().Add(-time.Hour)
			case "storage":
				s.q.db = root
			case "badref":
				refs = []string{"../path"}
			}
			if s.applyLocations(context.Background(), p.ID, refs)["Error"] == nil || s.q.history[0].File != h.File || s.q.jobs[0].Dir != s.q.dir {
				t.Fatal("unexpected change")
			}
		})
	}
}
func TestLocateScope(t *testing.T) {
	s, _, root := relocationFixture(t)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := scanLocations(ctx, root, s.q.history); err == nil {
		t.Fatal("missing cancellation")
	}
	inside := t.TempDir()
	if os.Symlink(filepath.Join(root, "课程"), filepath.Join(inside, "other")) == nil {
		if makePlan(t, s, inside).Rows[0].Reason == "" {
			t.Fatal("followed directory link")
		}
	}
}
