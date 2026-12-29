package main

import (
	"context"
	"errors"
	"fmt"

	"sync"
	"time"
)

var errDuplicate = errors.New("已跳过重复作品")

type job struct {
	Hashes                                                   []string `json:",omitempty"`
	RepairSizes                                              []int64  `json:",omitempty"`
	outputSizes                                              []int64
	HistoryRef                                               string `json:",omitempty"`
	claimed                                                  bool
	Repair                                                   bool
	Recipe                                                   recipe
	Token, Warning                                           string
	Files                                                    []string
	Attempt                                                  int
	Estimate                                                 int64
	pause                                                    bool
	Key                                                      int
	Link, ID, Title, Author, State, Note, Quality, Dir, File string
	Received, Size                                           int64
	Speed                                                    float64
	Compat                                                   bool
	cancel                                                   context.CancelFunc
}
type queue struct {
	db, warning string
	history     []record
	cfg         config
	throttle    time.Time
	mu          sync.Mutex
	jobs        []*job
	next        int
	dir, exe    string
	wake        chan struct{}
}

func newQueue(dir, exe string) *queue {
	return &queue{cfg: defaults(), dir: dir, exe: exe, wake: make(chan struct{}, 1)}
}
func (q *queue) notify() {
	select {
	case q.wake <- struct{}{}:
	default:
	}
}
func (q *queue) add(text string, compat bool) (int, error) {
	return q.enqueue(mixed(text), compat, false)
}
func (q *queue) enqueue(in []input, compat, reviewed bool) (int, error) {
	if len(in) == 0 {
		return 0, errors.New("没有识别到 B 站或抖音视频，请粘贴含链接的分享文案")
	}
	if len(in) > batchLimit {
		return 0, errors.New("每次最多可添加 200 条不同的作品链接")
	}
	q.mu.Lock()
	defer q.mu.Unlock()
	existing := findExisting(in, q.cfg.Recipe, compat, queueMatches(q.jobs, q.cfg.Recipe, compat), q.history)
	var added []input
	for _, v := range in {
		if existing[v.URL] == "" {
			added = append(added, v)
		}
	}
	if len(added) == 0 {
		if reviewed {
			return 0, nil
		}
		return 0, errors.New("已在队列或下载历史中。部分完成的作品请点「补齐缺项」")
	}
	if len(q.jobs)+len(added) > batchLimit {
		return 0, fmt.Errorf("需新增 %d 项，队列还可容纳 %d 项。请减少勾选或清理已完成项", len(added), batchLimit-len(q.jobs))
	}
	defer q.save()
	for _, v := range added {
		q.next++
		q.jobs = append(q.jobs, &job{Recipe: q.cfg.Recipe, Token: token(), Key: q.next, Link: v.URL, ID: v.ID, Dir: q.dir, State: "queued", Note: "等待下载", Compat: compat})
	}
	q.notify()
	return len(added), nil
}
func active(state string) bool {
	return state == "queued" || state == "parsing" || state == "downloading"
}
func (q *queue) update(key int, fn func(*job)) error {
	q.mu.Lock()
	defer q.mu.Unlock()
	for _, j := range q.jobs {
		if j.Key == key {
			fn(j)
			return nil
		}
	}
	return errors.New("找不到此任务")
}
func (q *queue) change(op string, key int, compat bool) error {
	switch op {
	case "clear", "clearDone":
		q.mu.Lock()
		defer q.mu.Unlock()
		defer q.save()
		keep := q.jobs[:0]
		for _, j := range q.jobs {
			if active(j.State) || j.State == "paused" || op == "clearDone" && j.State != "done" && j.State != "skipped" {
				keep = append(keep, j)
			} else {
				j.clean()
			}
		}
		q.jobs = keep
		return nil
	default:
		return q.manage(op, key)
	}
}

type view struct {
	Retry   *retryReport `json:",omitempty"`
	Warning string
	Dir     string
	Jobs    []job
	Added   int
	Error   string
}

func (q *queue) snapshot() view {
	q.mu.Lock()
	defer q.mu.Unlock()
	out := view{Warning: q.warning, Dir: q.dir, Jobs: make([]job, len(q.jobs))}
	for i, j := range q.jobs {
		out.Jobs[i] = *j
		out.Jobs[i].cancel = nil
	}
	return out
}
func (q *queue) choose(ctx context.Context) (*job, context.Context) {
	q.mu.Lock()
	defer q.mu.Unlock()
	n := 0
	for _, j := range q.jobs {
		if j.cancel != nil {
			n++
		}
	}
	if n >= q.cfg.Workers {
		return nil, nil
	}
	for _, j := range q.jobs {
		if j.State == "queued" {
			jobCtx, cancel := context.WithCancel(ctx)
			j.State = "parsing"
			j.Note = "正在识别作品"
			j.cancel = cancel
			return j, jobCtx
		}
	}
	return nil, nil
}
func (q *queue) hasQueued() bool {
	q.mu.Lock()
	defer q.mu.Unlock()
	for _, j := range q.jobs {
		if j.State == "queued" {
			return true
		}
	}
	return false
}
func (q *queue) setID(j *job, id string) error {
	if id == "" {
		return nil
	}
	q.mu.Lock()
	defer q.mu.Unlock()
	j.ID = id
	if q.historyHitExcept(id, j.Recipe, j.Compat, j.HistoryRef) {
		return errDuplicate
	}
	for _, t := range q.jobs {
		if j != t && id == t.ID && t.Recipe == j.Recipe && t.Compat == j.Compat && (t.claimed && t.cancel != nil || t.State == "partial") {
			return errDuplicate
		}
	}
	j.claimed = true
	return nil
}
