package main

import (
	"biliglow/douyin"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

type recipe struct {
	Video, Audio, Cover, Sub, Dan, Desc, Meta, Codec, Range, Template, Workflow string
	Height, FPS, Bitrate                                                        int
	Strict                                                                      bool
}
type config struct {
	Workers, Retries, Rate int
	Recipe                 recipe
}

func defaults() config { return config{Workers: 2, Retries: 2, Recipe: recipe{Video: "mp4"}} }
func allowed(v, list string) bool {
	return v == "" || strings.Contains(" "+list+" ", " "+v+" ") && !strings.Contains(v, " ")
}
func (c config) valid() bool {
	r := c.Recipe
	return c.Workers >= 1 && c.Workers <= 5 && c.Retries >= 0 && c.Retries <= 8 && c.Rate >= 0 && c.Rate <= 1000000 && len(r.Template) < 500 && r.Height >= 0 && r.Height <= 4320 && r.FPS >= 0 && r.FPS <= 120 && r.Bitrate >= 0 && r.Bitrate <= 1024 && allowed(r.Video, "mp4 mkv") && allowed(r.Audio, "m4a mp3 flac") && allowed(r.Cover, "jpg png webp") && allowed(r.Sub, "srt txt ass") && allowed(r.Dan, "xml ass") && allowed(r.Desc, "txt md") && allowed(r.Meta, "json csv") && allowed(r.Codec, "avc hev av01") && allowed(r.Range, "hdr dv sdr") && allowed(r.Workflow, "archive compress study handoff") && r.Video+r.Audio+r.Cover+r.Sub+r.Dan+r.Desc+r.Meta != ""
}

type record struct {
	Hashes                                             []string `json:",omitempty"`
	Sizes                                              []int64  `json:",omitempty"`
	Ref                                                string
	Link, ID, Title, Author, File, Quality, When, Note string
	Bytes                                              int64
	Recipe                                             recipe
	Compat                                             bool
	Files                                              []string
}
type diskState struct {
	Jobs    []*job
	History []record
	Next    int
	Config  config
}

func token() string { var b [16]byte; rand.Read(b[:]); return hex.EncodeToString(b[:]) }
func atomicFile(path string, data []byte) error {
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		return err
	}
	f, e := os.CreateTemp(filepath.Dir(path), ".save-*")
	if e != nil {
		return e
	}
	defer os.Remove(f.Name())
	_, e = f.Write(data)
	ce := f.Close()
	if e != nil {
		return e
	}
	if ce != nil {
		return ce
	}
	return os.Rename(f.Name(), path)
}
func (q *queue) save() {
	if q.db == "" {
		return
	}
	b, e := json.Marshal(diskState{q.jobs, q.history, q.next, q.cfg})
	if e != nil || atomicFile(q.db, b) != nil {
		q.warning = "队列无法保存，请检查配置目录与磁盘空间"
	} else {
		q.warning = ""
	}
}
func (q *queue) restore(path string) {
	if path == "" {
		return
	}
	q.db = filepath.Join(filepath.Dir(path), "tasks-v2.json")
	b, e := os.ReadFile(q.db)
	if os.IsNotExist(e) {
		return
	}
	var d diskState
	if e != nil || json.Unmarshal(b, &d) != nil || !d.Config.valid() {
		q.warning = "无法读取任务记录，已保留原文件，本次不写入"
		q.db = ""
		return
	}
	q.next = d.Next
	q.cfg = d.Config
	q.history = d.History
	seenRefs := map[string]bool{}
	for i := range q.history {
		h := &q.history[i]
		if !validToken(h.Ref) || seenRefs[h.Ref] {
			h.Ref = token()
		}
		seenRefs[h.Ref] = true
	}
	for _, j := range d.Jobs {
		if j == nil || !filepath.IsAbs(j.Dir) || !validToken(j.Token) || !validInput(j.Link) {
			continue
		}
		check := q.cfg
		check.Recipe = j.Recipe
		if !check.valid() {
			continue
		}
		if j.State == "done" && j.Warning != "" {
			j.State = "partial"
		}
		if active(j.State) {
			j.State = "paused"
			j.Note = "上次未完成，点击继续"
		}
		j.Speed = 0
		q.jobs = append(q.jobs, j)
	}
}
func validToken(k string) bool    { _, e := hex.DecodeString(k); return len(k) == 32 && e == nil }
func validInput(link string) bool { a := mixed(link); return len(a) == 1 && a[0].URL == link }
func mixed(s string) []input {
	seen := map[string]bool{}
	var out []input
	for _, line := range strings.Split(s, "\n") {
		a := extractInputs(line)
		for _, v := range douyin.Inputs(line) {
			a = append(a, input{v.URL, v.URL})
		}
		for _, v := range a {
			if !seen[v.URL] {
				seen[v.URL] = true
				out = append(out, v)
			}
		}
	}
	return out
}
func dy(link string) bool    { return strings.Contains(link, "douyin.com/") }
func (j *job) cache() string { return filepath.Join(j.Dir, ".shiguang-"+j.Token) }
func (j *job) clean() {
	if validToken(j.Token) {
		os.RemoveAll(j.cache())
	}
}
func (q *queue) historyHit(link string, r recipe, c bool) bool {
	return q.historyHitExcept(link, r, c, "")
}
func (q *queue) historyHitExcept(link string, r recipe, c bool, except string) bool {
	for i := len(q.history) - 1; i >= 0; i-- {
		h := q.history[i]
		if except != "" && h.Ref == except {
			continue
		}
		if (h.ID == link || h.Link == link) && r == h.Recipe && c == h.Compat && h.available() {
			return true
		}
	}
	return false
}
func (q *queue) manage(op string, key int) error {
	if key <= 0 && op != "pauseAll" && op != "resumeAll" {
		return errors.New("缺少有效的任务编号，请刷新队列")
	}
	q.mu.Lock()
	defer q.mu.Unlock()
	defer q.save()
	defer q.notify()
	for _, j := range q.jobs {
		if key != 0 && key != j.Key {
			continue
		}
		switch op {
		case "pause", "pauseAll":
			if j.State == "queued" {
				j.State = "paused"
				j.Note = "已暂停"
			} else if j.cancel != nil {
				j.pause = true
				j.cancel()
				j.Note = "正在暂停"
			}
		case "resume", "resumeAll":
			if j.State == "paused" {
				j.State = "queued"
				j.pause = false
				j.Note = "等待继续"
				j.Attempt = 0
			}
		case "cancel":
			if j.cancel != nil {
				j.pause = false
				j.cancel()
				j.Note = "正在取消"
			} else if j.State == "queued" || j.State == "paused" || j.State == "failed" {
				j.State = "cancelled"
				j.Note = "已取消"
				j.clean()
			}
		case "retry":
			if j.State == "partial" || j.State == "failed" || j.State == "cancelled" {
				q.retry(j)
			}
		}
	}
	return nil
}
func (q *queue) retry(j *job) { q.prepareRetry(j, false) }
func (q *queue) prepareRetry(j *job, original bool) {
	if j.State == "partial" {
		j.Repair = true
	}
	if !original && !j.Repair && j.Dir != q.dir {
		j.clean()
		j.Dir = q.dir
		j.Token = token()
	}
	j.State = "queued"
	j.Note = "等待重试"
	j.Received = 0
	j.Size = 0
	if j.Repair {
		j.Note = "等待补齐文件"
	}
	j.Attempt = 0
	j.pause = false
	j.Speed = 0
}
func (q *queue) worker(ctx context.Context) {
	var group sync.WaitGroup
	defer group.Wait()
	for ctx.Err() == nil {
		j, c := q.choose(ctx)
		if j == nil {
			select {
			case <-ctx.Done():
				return
			case <-q.wake:
				continue
			}
		}
		group.Add(1)
		go func() { defer group.Done(); defer q.notify(); q.execute(ctx, c, j) }()
	}
}
func (q *queue) execute(parent, ctx context.Context, j *job) {
	var path string
	var e error
	for {
		path, e = q.run(ctx, j)
		q.mu.Lock()
		if e == nil || ctx.Err() != nil || j.Attempt >= q.cfg.Retries || !transient(e) {
			break
		}
		j.Attempt++
		delay := time.Duration(1<<min(5, j.Attempt)) * time.Second
		j.Note = "网络异常，稍后自动重试"
		j.State = "parsing"
		j.Speed = 0
		q.mu.Unlock()
		select {
		case <-ctx.Done():
		case <-time.After(delay):
		}
		if ctx.Err() != nil {
			q.mu.Lock()
			break
		}
	}
	defer q.mu.Unlock()
	defer q.save()
	j.Speed = 0
	switch {
	case e == nil:
		j.State = "done"
		j.Note = "已保存"
		if j.Warning != "" {
			j.State = "partial"
			j.Note = "部分完成 · " + j.Warning
		}
		q.remember(j, path, time.Now().Format("2006-01-02 15:04:05"))
		j.File, _ = filepath.Rel(j.Dir, path)
		j.Repair = false
	case errors.Is(e, errDuplicate):
		j.State = "skipped"
		j.Note = "同一作品已在处理或已保存，未重复下载"
		j.clean()
	case parent.Err() != nil || j.pause:
		j.State = "paused"
		j.Note = "已暂停"
	case ctx.Err() != nil:
		j.State = "cancelled"
		j.Note = "已取消"
		j.clean()
	default:
		j.State = "failed"
		j.Note = e.Error()
	}
	j.cancel()
	j.cancel = nil
	j.claimed = false
}
func transient(e error) bool {
	if errors.Is(e, context.DeadlineExceeded) {
		return true
	}
	for _, s := range []string{"网络", "超时", "连接", "中断", "HTTP 5", "HTTP 408", "HTTP 429", "不完整"} {
		if strings.Contains(e.Error(), s) {
			return true
		}
	}
	return false
}
