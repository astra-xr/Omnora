package main

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
)

// Clients select server-side history records by reference. Paths, download
// options and URLs always come from the stored record, never from a form.
type fileCheck struct {
	State                  string
	Found, Total, Verified int
	Bytes                  int64
	Problems               []string
}

func recordedFiles(h record) []string {
	paths := []string{h.File}
	for _, file := range h.Files {
		if file != h.File {
			paths = append(paths, file)
		}
	}
	return paths
}

func checkRecord(h record) fileCheck {
	c, _ := inspectPaths(h)
	return c
}

func inspectPaths(h record) (fileCheck, []int64) {
	paths := recordedFiles(h)
	c := fileCheck{State: "ready", Total: len(paths)}
	dir := filepath.Dir(h.File)
	sizes := make([]int64, len(paths))
	for i, f := range paths {
		name := filepath.Base(f)
		if !filepath.IsAbs(f) || filepath.Dir(f) != dir || filepath.Clean(f) != f {
			c.Problems = append(c.Problems, "记录路径异常，请核对原文件")
			c.State = "blocked"
			continue
		}
		st, err := os.Lstat(f)
		switch {
		case errors.Is(err, os.ErrNotExist):
			c.Problems = append(c.Problems, "未找到 · "+name)
		case err != nil || !st.Mode().IsRegular():
			c.State = "blocked"
			c.Problems = append(c.Problems, "无法读取或不是普通文件 · "+name)
		case st.Size() == 0:
			c.Problems = append(c.Problems, "空文件 · "+name)
		default:
			c.Found++
			sizes[i] = st.Size()
			c.Bytes += st.Size()
		}
	}
	if c.State != "blocked" {
		switch {
		case c.Found == 0:
			c.State = "missing"
		case c.Found < c.Total || h.Note != "":
			c.State = "partial"
		}
	}
	if c.State != "ready" {
		if st, err := os.Stat(dir); err != nil || !st.IsDir() {
			c.State = "blocked"
			c.Problems = append(c.Problems, "原目录不可用，请确认磁盘已连接、目录未移动。")
		}
	}
	return c, sizes
}

func (q *queue) historyTargets(refs []string) ([]record, error) {
	if len(refs) == 0 || len(refs) > batchLimit {
		return nil, errors.New("每次请选择 1 至 200 条记录")
	}
	seen := map[string]bool{}
	for _, ref := range refs {
		if !validToken(ref) || seen[ref] {
			return nil, errors.New("记录编号异常，请重新打开下载历史")
		}
		seen[ref] = true
	}
	q.mu.Lock()
	defer q.mu.Unlock()
	records := make(map[string]record, len(refs))
	for _, h := range q.history {
		if seen[h.Ref] {
			records[h.Ref] = h
		}
	}
	out := make([]record, 0, len(refs))
	for _, ref := range refs {
		if h, ok := records[ref]; ok {
			out = append(out, h)
		}
	}
	return out, nil
}

func (q *queue) historyAction(ctx context.Context, op string, refs []string) dict {
	targets, e := q.historyTargets(refs)
	if e != nil {
		return dict{"Error": e.Error()}
	}
	if op == "openHistory" {
		if len(targets) != 1 || len(refs) != 1 || !filepath.IsAbs(targets[0].File) {
			return dict{"Error": "记录已变化，请刷新下载历史"}
		}
		dir := filepath.Dir(targets[0].File)
		if st, e := os.Stat(dir); e != nil || !st.IsDir() || explore(dir) != nil {
			return dict{"Error": "无法打开原目录，请检查路径或磁盘连接"}
		}
		return dict{}
	}
	if op == "enrollHistory" {
		if len(refs) != 1 || len(targets) != 1 {
			return dict{"Error": "请选择一条有效历史记录"}
		}
		return q.enrollHistory(ctx, targets[0])
	}
	checks := make(map[string]fileCheck, len(refs))
	for _, h := range targets {
		if ctx.Err() != nil {
			return dict{"Error": "检查已停止"}
		}
		c := validateHistory(ctx, h, op == "verifyHistory")
		// If a missing or truncated file already proves the need for repair,
		// leave the full read of any reusable media to the worker.
		if op == "repairHistory" && c.State == "ready" && len(h.Hashes) > 0 {
			c = validateHistory(ctx, h, true)
		}
		checks[h.Ref] = c
	}
	if op == "checkHistory" || op == "verifyHistory" {
		return dict{"Checks": checks}
	}
	if op != "repairHistory" || ctx.Err() != nil {
		return dict{"Error": "未提交任务，请重试"}
	}
	return q.enqueueHistory(refs, checks)
}

func repairStem(h record) string {
	name := filepath.Base(h.File)
	for _, ext := range suffixes(h.Recipe) {
		if strings.HasSuffix(name, ext) {
			return strings.TrimSuffix(name, ext)
		}
	}
	return ""
}

// Revalidate references under the queue lock. An intervening repair replaces
// its reference, and a history clear invalidates every outstanding selection.
func (q *queue) enqueueHistory(refs []string, checks map[string]fileCheck) dict {
	q.mu.Lock()
	defer q.mu.Unlock()
	history := make(map[string]record, len(q.history))
	for _, h := range q.history {
		history[h.Ref] = h
	}
	var added []string
	skipped := map[string]string{}
	for _, ref := range refs {
		h, ok := history[ref]
		c := checks[ref]
		cfg := q.cfg
		cfg.Recipe = h.Recipe
		switch {
		case !ok || c.State == "":
			skipped[ref] = "记录已变化，请刷新"
		case c.State == "ready" || c.State == "verified" || c.State == "unverified":
			skipped[ref] = "文件已齐全"
		case c.State != "partial" && c.State != "missing" && c.State != "changed":
			skipped[ref] = "请先检查原目录和文件权限"
		case !cfg.valid() || !validInput(h.Link) || !validInput(h.ID) || repairStem(h) == "":
			skipped[ref] = "记录缺少有效来源或输出设置，请重新添加"
		default:
			var reuse *job
			for _, j := range q.jobs {
				if h.Compat != j.Compat || j.Recipe != h.Recipe || j.ID != h.ID && j.Link != h.Link {
					continue
				}
				same := filepath.Join(j.Dir, j.File) == h.File
				if active(j.State) || j.State == "paused" || !same && (j.State == "partial" || j.Repair) {
					skipped[ref] = "同一作品已有待处理任务"
					break
				}
				if same && (j.State == "done" || j.State == "partial" || j.Repair) {
					reuse = j
				}
			}
			if skipped[ref] != "" {
				continue
			}
			if reuse == nil {
				if len(q.jobs) >= batchLimit {
					skipped[ref] = "队列已满，请先移除已完成项"
					continue
				}
				q.next++
				reuse = &job{Token: token(), Key: q.next, Dir: filepath.Dir(h.File), File: filepath.Base(h.File)}
				q.jobs = append(q.jobs, reuse)
			}
			reuse.HistoryRef = ref
			reuse.Repair = true
			reuse.Link, reuse.ID, reuse.Title, reuse.Author = h.Link, h.ID, h.Title, h.Author
			reuse.Quality, reuse.Recipe, reuse.Compat = h.Quality, h.Recipe, h.Compat
			reuse.Files = recordedFiles(h)
			reuse.Hashes = h.Hashes
			reuse.RepairSizes = h.Sizes
			q.retry(reuse)
			added = append(added, ref)
		}
	}
	if len(added) > 0 {
		q.save()
		q.notify()
	}
	return dict{"Checks": checks, "Added": len(added), "Accepted": added, "Skipped": skipped, "Warning": q.warning}
}
