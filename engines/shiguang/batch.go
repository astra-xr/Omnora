package main

import (
	"errors"
	"path/filepath"
	"strings"
)

const batchLimit = 200

type season struct {
	Title    string
	Sections []struct{ Episodes []struct{ Bvid string } }
}

type batchPlan struct {
	Links   []string
	Ignored []int
	Error   string
}

func planBatch(text string) batchPlan {
	var plan batchPlan
	seen := map[string]bool{}
	for i, line := range strings.Split(text, "\n") {
		if strings.TrimSpace(line) == "" {
			continue
		}
		items := mixed(line)
		if len(items) == 0 {
			plan.Ignored = append(plan.Ignored, i+1)
		}
		for _, item := range items {
			if seen[item.URL] {
				continue
			}
			seen[item.URL] = true
			if len(seen) > batchLimit {
				return batchPlan{Error: "每批最多采集 200 条不同链接，请分批导入"}
			}
			plan.Links = append(plan.Links, item.URL)
		}
	}
	if len(plan.Links) == 0 {
		plan.Error = "没有识别到视频，请检查链接或编号"
	}
	return plan
}

func (q *queue) retryFailed() (int, error) {
	report := q.retryIssues(nil)
	return report.Queued, nil
}

type retryReport struct {
	Queued, Duplicates, Changed int
}

// Empty selections must never turn into a retry of the whole queue.
func (q *queue) retrySelected(keys []int) (retryReport, error) {
	if len(keys) == 0 || len(keys) > batchLimit {
		return retryReport{}, errors.New("请选择 1 至 200 个异常任务")
	}
	selected := make(map[int]bool, len(keys))
	for _, key := range keys {
		if key <= 0 || selected[key] {
			return retryReport{}, errors.New("任务编号无效或重复，请刷新后重新选择")
		}
		selected[key] = true
	}
	return q.retryIssues(selected), nil
}

// Resolve stale selections and duplicates under the same lock as the change.
// Prefer repairing a partial job to starting an overlapping failed job.
func (q *queue) retryIssues(selected map[int]bool) retryReport {
	q.mu.Lock()
	defer q.mu.Unlock()
	return q.retryLocked(selected, false)
}

// Only the existing server-side job determines the destination. A stale
// inspection cannot redirect a newer job or discard its cache.
func (q *queue) retryOriginal(key int, expected string) (retryReport, error) {
	q.mu.Lock()
	defer q.mu.Unlock()
	for _, j := range q.jobs {
		if j.Key == key && j.Token == expected && validToken(expected) && j.State == "failed" && j.cancel == nil {
			return q.retryLocked(map[int]bool{key: true}, true), nil
		}
	}
	return retryReport{}, errors.New("任务已变化，请重新检查断点")
}

func (q *queue) retryLocked(selected map[int]bool, original bool) retryReport {
	var report retryReport
	type target struct {
		Key    string
		Recipe recipe
		Compat bool
	}
	seen := map[target]bool{}
	// Only stat an existing output when a requested retry has the same target.
	done := map[target][]*job{}
	recordTarget := func(j *job, key string) {
		if key == "" {
			return
		}
		t := target{key, j.Recipe, j.Compat}
		if j.State == "done" {
			done[t] = append(done[t], j)
		} else {
			seen[t] = true
		}
	}
	mark := func(j *job) {
		recordTarget(j, j.Link)
		if j.ID != j.Link {
			recordTarget(j, j.ID)
		}
	}
	blocked := func(t target) bool {
		if seen[t] {
			return true
		}
		for _, j := range done[t] {
			if j.File == "" || (record{File: filepath.Join(j.Dir, j.File), Files: j.Files, Sizes: j.RepairSizes}).available() {
				return true
			}
		}
		return false
	}
	var repairs, failed []*job
	for _, j := range q.jobs {
		repair := j.State == "partial" || j.State == "failed" && j.Repair
		if active(j.State) || j.State == "paused" || j.State == "done" {
			mark(j)
		}
		if selected != nil && !selected[j.Key] {
			if repair {
				mark(j)
			}
			continue
		}
		if repair {
			repairs = append(repairs, j)
		} else if j.State == "failed" {
			failed = append(failed, j)
		}
	}
	if selected != nil {
		report.Changed = len(selected) - len(repairs) - len(failed)
	}
	for _, j := range append(repairs, failed...) {
		if blocked(target{j.Link, j.Recipe, j.Compat}) || blocked(target{j.ID, j.Recipe, j.Compat}) {
			report.Duplicates++
			continue
		}
		mark(j)
		q.prepareRetry(j, original)
		report.Queued++
	}
	if report.Queued > 0 {
		q.save()
		q.notify()
	}
	return report
}
