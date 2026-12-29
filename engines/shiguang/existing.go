package main

import (
	"errors"
	"os"
	"strings"
)

const (
	savedOutput = "已保存"
	inQueue     = "已在队列"
	needsRepair = "待补齐"
)

// A history entry can suppress a new job only if every recorded file is
// still present, nonempty and matches any recorded size. A partial output can be repaired separately.
func (h record) available() bool {
	if h.Note != "" || h.File == "" {
		return false
	}
	paths := recordedFiles(h)
	if len(h.Sizes) > 0 && len(h.Sizes) != len(paths) {
		return false
	}
	for i, path := range paths {
		st, err := os.Lstat(path)
		if err != nil || !st.Mode().IsRegular() || st.Size() <= 0 || len(h.Sizes) > 0 && st.Size() != h.Sizes[i] {
			return false
		}
	}
	return true
}

func queueMatches(jobs []*job, r recipe, compat bool) map[string]string {
	matches := make(map[string]string)
	for _, j := range jobs {
		if j.Recipe != r || j.Compat != compat || !(active(j.State) || j.State == "paused" || j.State == "partial") {
			continue
		}
		reason := inQueue
		if j.State == "partial" {
			reason = needsRepair
		}
		matches[j.Link] = reason
		if j.ID != "" {
			matches[j.ID] = reason
		}
	}
	return matches
}

// Check the history once for the whole selection. No media requests.
func findExisting(in []input, r recipe, compat bool, queued map[string]string, history []record) map[string]string {
	wanted := make(map[string]bool, len(in))
	found := make(map[string]string)
	for _, item := range in {
		if why := queued[item.URL]; why != "" {
			found[item.URL] = why
		} else {
			wanted[item.URL] = true
		}
	}
	for i := len(history) - 1; i >= 0 && len(wanted) > 0; i-- {
		h := history[i]
		if (!wanted[h.ID] && !wanted[h.Link]) || h.Compat != compat || h.Recipe != r || !h.available() {
			continue
		}
		for _, k := range []string{h.ID, h.Link} {
			if wanted[k] {
				found[k] = savedOutput
				delete(wanted, k)
			}
		}
	}
	return found
}

// Reviewed selections use exactly one canonical key per line. Never silently
// accept a partial parse and then clear the user's entire selection.
func checkedKeys(text string, limit int) ([]input, error) {
	if text == "" || strings.Count(text, "\n") >= limit {
		return nil, errors.New("勾选项数量超出本次限制，请缩小范围")
	}
	in := mixed(text)
	keys := strings.Split(text, "\n")
	if len(in) != len(keys) {
		return nil, errors.New("勾选项重复或无法识别，请重新采集")
	}
	for i, k := range keys {
		if in[i].URL != k {
			return nil, errors.New("勾选的作品编号无效，请重新采集")
		}
	}
	return in, nil
}

func (q *queue) checkExisting(text string, compat bool) dict {
	in, err := checkedKeys(text, 10000)
	if err != nil {
		return dict{"Error": err.Error()}
	}
	q.mu.Lock()
	r := q.cfg.Recipe
	queued := queueMatches(q.jobs, r, compat)
	history := append([]record(nil), q.history...)
	q.mu.Unlock()
	return dict{"Existing": findExisting(in, r, compat, queued, history)}
}
