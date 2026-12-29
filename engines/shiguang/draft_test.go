package main

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestCollectionDraft(t *testing.T) {
	dir := t.TempDir()
	s := service{config: filepath.Join(dir, "settings.json")}
	var d draft
	if err := json.Unmarshal([]byte(`{"Links":["BV1xx411c7mD?p=1","av2?p=1","av3?p=1"],"Chosen":["BV1xx411c7mD?p=2"],"Defaults":["BV1xx411c7mD?p=1"],"Manual":["BV1xx411c7mD?p=2"],"Failed":["av2?p=1"],"Pending":["av3?p=1"],"Videos":[{"Bvid":"BV1xx411c7mD","Title":"分集","Pages":[{"Part":"甲"},{"Part":"乙"}],"Pic":"secret-pic"}],"Cookie":"secret-cookie","Text":"secret-paste"}`), &d); err != nil {
		t.Fatal(err)
	}
	got := s.draftOp("saveDraft", d)
	if got["Count"] != 1 || got["Pending"] != 1 || got["Saved"] == "" {
		t.Fatal(got)
	}
	path := filepath.Join(dir, "collection-v1.json")
	raw, e := os.ReadFile(path)
	if e != nil || strings.Contains(string(raw), "secret") {
		t.Fatal(e, string(raw))
	}
	invalid := d
	invalid.Chosen = []string{"BV1xx411c7mD?p=3"}
	if s.draftOp("saveDraft", invalid)["Error"] == nil {
		t.Fatal("unknown page accepted")
	}
	invalid = d
	invalid.Pending = d.Failed
	if invalid.valid() {
		t.Fatal("same key in failed and pending")
	}
	loaded := s.draftOp("loadDraft", draft{})["Draft"].(draft)
	if loaded.Chosen[0] != d.Chosen[0] || loaded.Videos[0].Pages[1].Part != "乙" || len(loaded.Manual) != 1 || len(loaded.Failed) != 1 {
		t.Fatal(loaded)
	}
	if err := os.WriteFile(path, []byte("{"), 0600); err != nil {
		t.Fatal(err)
	}
	if s.draftOp("draftInfo", draft{})["Error"] == nil {
		t.Fatal("corrupt draft accepted")
	}
	for range 2 {
		if got := s.draftOp("deleteDraft", draft{}); len(got) != 0 {
			t.Fatal(got)
		}
	}
	if len(s.draftOp("loadDraft", draft{})) != 0 {
		t.Fatal("draft not deleted")
	}
}

func TestResolvedDuplicateClaim(t *testing.T) {
	for _, reverse := range []bool{true, false} {
		q := newQueue(t.TempDir(), "")
		if n, e := q.add("https://b23.tv/abc1234 BV1xx411c7mD", false); e != nil || n != 2 {
			t.Fatal(n, e)
		}
		a, _ := q.choose(context.Background())
		b, _ := q.choose(context.Background())
		defer a.cancel()
		defer b.cancel()
		if reverse {
			a, b = b, a
		}
		const id = "BV1xx411c7mD?p=1"
		if err := q.setID(a, id); err != nil {
			t.Fatal(err)
		}
		if !errors.Is(q.setID(b, id), errDuplicate) {
			t.Fatal("duplicate not detected")
		}
		if err := q.setID(a, id); err != nil {
			t.Fatal("own retry", err)
		}
		if err := q.setID(b, "BV1xx411c7mD?p=2"); err != nil {
			t.Fatal("different P", err)
		}
		b.Compat = true
		if err := q.setID(b, id); err != nil {
			t.Fatal("different recipe", err)
		}
	}
}

func TestKeepIncompleteJobs(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	for _, state := range []string{"done", "partial", "paused", "skipped", "failed", "queued", "cancelled"} {
		q.jobs = append(q.jobs, &job{State: state, Dir: q.dir, Token: token(), Recipe: q.cfg.Recipe, Link: "BV1xx411c7mD?p=1"})
	}
	if err := q.change("clearDone", 0, false); err != nil {
		t.Fatal(err)
	}
	if len(q.jobs) != 5 {
		t.Fatal(len(q.jobs))
	}
	for i, state := range []string{"partial", "paused", "failed", "queued", "cancelled"} {
		if q.jobs[i].State != state {
			t.Fatal(state)
		}
	}
	q.jobs = q.jobs[:1]
	if n, e := q.add("BV1xx411c7mD", false); n != 0 || e == nil {
		t.Fatal("duplicate partial job")
	}
}
