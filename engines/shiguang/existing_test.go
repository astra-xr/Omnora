package main

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestExistingFilesAndSelection(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	r := q.cfg.Recipe
	file := filepath.Join(q.dir, "saved.mp4")
	sub := filepath.Join(q.dir, "saved.srt")
	write := func(path, data string) {
		t.Helper()
		if e := os.WriteFile(path, []byte(data), 0600); e != nil {
			t.Fatal(e)
		}
	}
	write(file, "media")
	q.history = []record{{File: file, Link: "https://b23.tv/abc", ID: "BV1xx411c7mD?p=1", Recipe: r, Files: []string{file, sub}}}
	q.jobs = []*job{
		{Link: "av2?p=1", ID: "BV1xx411c7mD?p=2", Recipe: r, State: "partial"},
		{Link: "av3?p=1", Recipe: r, State: "paused"},
		{Link: "av4?p=1", Recipe: r, State: "failed"},
	}
	text := "BV1xx411c7mD?p=1\nBV1xx411c7mD?p=2\nav3?p=1\nav4?p=1"
	check := func(saved bool) {
		t.Helper()
		found := q.checkExisting(text, false)["Existing"].(map[string]string)
		if (found["BV1xx411c7mD?p=1"] == savedOutput) != saved || found["BV1xx411c7mD?p=2"] != needsRepair || found["av3?p=1"] != inQueue || found["av4?p=1"] != "" {
			t.Fatal(found)
		}
		if q.historyHit("https://b23.tv/abc", r, false) != saved {
			t.Fatal("inconsistent history")
		}
	}
	check(false)
	write(sub, "")
	check(false)
	write(sub, "captions")
	check(true)
	if len(q.checkExisting(text, true)["Existing"].(map[string]string)) != 0 {
		t.Fatal("different compat")
	}
	q.cfg.Recipe.Height = 720
	if len(q.checkExisting(text, false)["Existing"].(map[string]string)) != 0 {
		t.Fatal("different recipe")
	}
	q.cfg.Recipe = r
	write(file, "")
	check(false)
}

func TestReviewedKeys(t *testing.T) {
	for _, s := range []string{"", "x", "av1?p=1\ninvalid", "av1?p=1\nav1?p=1", "av1?p=1\nav2?p=1\nav3?p=1", "prefix av1?p=1"} {
		if _, e := checkedKeys(s, 2); e == nil {
			t.Fatal(s)
		}
	}
	in, e := checkedKeys("BV1xx411c7mD?p=3\nhttps://www.douyin.com/video/7312345678901234567", 2)
	if e != nil || len(in) != 2 {
		t.Fatal(in, e)
	}
}

func TestStagedSubmission(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	var keys []string
	for p := 1; p <= 230; p++ {
		keys = append(keys, fmt.Sprintf("BV1xx411c7mD?p=%d", p))
	}
	submit := func(s []string, n int, wantErr bool) {
		t.Helper()
		in, e := checkedKeys(strings.Join(s, "\n"), batchLimit)
		if e != nil {
			t.Fatal(e)
		}
		got, e := q.enqueue(in, false, true)
		if (e != nil) != wantErr || got != n {
			t.Fatal(got, e)
		}
	}
	submit(keys[:200], 200, false)
	submit(keys[199:], 0, true)
	submit(keys[:200], 0, false)
	if len(q.jobs) != 200 || q.next != 200 {
		t.Fatal("changed on overflow or replay")
	}
	for i := range 30 {
		q.jobs[i].State = "done"
	}
	if err := q.change("clearDone", 0, false); err != nil {
		t.Fatal(err)
	}
	submit(keys[199:], 30, false)
	if len(q.jobs) != 200 || q.next != 230 || q.jobs[199].Link != keys[229] {
		t.Fatal("missing page")
	}
}
