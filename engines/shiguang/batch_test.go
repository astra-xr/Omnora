package main

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
)

func TestPlan(t *testing.T) {
	p := planBatch("第一行\nav1 av1\nBV1xx411c7mD?p=2\nhttps://b23.tv/abc")
	if len(p.Ignored) != 1 || p.Ignored[0] != 1 || len(p.Links) != 3 || p.Links[1] != "BV1xx411c7mD?p=2" {
		t.Fatal(p)
	}
}
func TestBatchLimits(t *testing.T) {
	var b strings.Builder
	for i := 1; i <= 200; i++ {
		fmt.Fprintf(&b, "av%d\n", i)
	}
	q := newQueue(t.TempDir(), "")
	if n, e := q.add(b.String(), false); n != 200 || e != nil {
		t.Fatal(n, e)
	}
	if n, e := q.add("av201", false); n != 0 || e == nil {
		t.Fatal(n, e)
	}
	if planBatch(b.String()+"av201").Error == "" {
		t.Fatal("batch overflow")
	}
}
func TestRetryFailed(t *testing.T) {
	q := newQueue(t.TempDir(), "")
	q.add("av1 av2 av3 av4", true)
	q.jobs[0].State = "done"
	q.jobs[1].State = "cancelled"
	q.jobs[2].State = "failed"
	q.jobs[3].State = "failed"
	q.jobs[3].ID = q.jobs[0].ID
	if n, _ := q.retryFailed(); n != 1 || q.jobs[2].State != "queued" || !q.jobs[2].Compat || q.jobs[1].State != "cancelled" {
		t.Fatal(q.snapshot())
	}
}
func TestSeason(t *testing.T) {
	var v video
	if e := json.Unmarshal([]byte(`{"ugc_season":{"sections":[{"episodes":[{"bvid":"BV1xx411c7mD"}]}]}}`), &v); e != nil || v.Season.Sections[0].Episodes[0].Bvid != "BV1xx411c7mD" {
		t.Fatal(e)
	}
}
