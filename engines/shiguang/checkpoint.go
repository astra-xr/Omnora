package main

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"hash"
	"io"
	"os"
	"path/filepath"
	"strings"
)

// Both the read-only inspector and the downloader use the same prefix checks.
// Do not expose origin validators, local paths or stream keys to the inspector.
func readCheckpoint(path string) (checkpoint, error) {
	var cp checkpoint
	st, err := os.Lstat(path + ".json")
	if err != nil {
		return cp, err
	}
	invalid := errors.New("断点记录无效")
	if !st.Mode().IsRegular() || st.Size() > 16<<10 {
		return cp, invalid
	}
	b, e := os.ReadFile(path + ".json")
	if e != nil || json.Unmarshal(b, &cp) != nil || !checksumOK(cp.Key) || !checksumOK(cp.Digest) || cp.Written <= 0 || cp.Written > cp.Total || cp.Done != (cp.Written == cp.Total) || strings.ContainsAny(cp.Tag, "\r\n") || strings.HasPrefix(cp.Tag, "W/") {
		return checkpoint{}, invalid
	}
	return cp, nil
}

func verifyPrefix(ctx context.Context, path string, cp checkpoint, h hash.Hash) error {
	st, e := os.Lstat(path)
	if e != nil || !st.Mode().IsRegular() {
		return errors.New("缓存文件缺失或不可读")
	}
	if cp.Written > st.Size() || cp.Done && st.Size() != cp.Written {
		return errors.New("缓存长度不符")
	}
	f, e := os.Open(path)
	if e != nil {
		return errors.New("无法读取缓存")
	}
	defer f.Close()
	stable := func(fi os.FileInfo, e error) bool {
		return e == nil && os.SameFile(st, fi) && st.Size() == fi.Size() && st.ModTime().Equal(fi.ModTime())
	}
	if !stable(f.Stat()) {
		return errors.New("缓存文件已改变")
	}
	buf := make([]byte, min(cp.Written, 256<<10))
	for left := cp.Written; left > 0; {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		n, e := io.ReadFull(f, buf[:min(left, int64(len(buf)))])
		if e != nil {
			return errors.New("读取断点失败")
		}
		h.Write(buf[:n])
		left -= int64(n)
	}
	if !stable(f.Stat()) || !stable(os.Lstat(path)) {
		return errors.New("校验时缓存发生变化")
	}
	if fmt.Sprintf("%x", h.Sum(nil)) != cp.Digest {
		return errors.New("缓存内容与断点不符")
	}
	return nil
}

type cacheTrack struct {
	Name, State, Note string
	Written, Total    int64
}

func inspectTrack(ctx context.Context, path, name string) *cacheTrack {
	cp, e := readCheckpoint(path)
	row := &cacheTrack{Name: name, State: "invalid"}
	if e != nil {
		if os.IsNotExist(e) {
			if _, err := os.Lstat(path); os.IsNotExist(err) {
				return nil
			}
			row.Note = "缺少有效断点"
		} else {
			row.Note = "断点记录不可用"
		}
		return row
	}
	if e = verifyPrefix(ctx, path, cp, sha256.New()); e != nil {
		row.Note = e.Error()
		return row
	}
	row.Written, row.Total = cp.Written, cp.Total
	switch {
	case cp.Done:
		row.State = "complete"
		row.Note = "缓存完整"
	case cp.Tag == "":
		row.State = "restart"
		row.Note = "缺少来源版本标记，需重新下载"
	default:
		row.State = "resume"
		row.Note = "本地校验通过，等待来源确认"
	}
	return row
}
func (q *queue) cacheJob(key int) (job, bool) {
	q.mu.Lock()
	defer q.mu.Unlock()
	for _, j := range q.jobs {
		if j.Key == key && j.cancel == nil && validToken(j.Token) && filepath.IsAbs(j.Dir) && (j.State == "paused" || j.State == "failed") {
			return *j, j.State == "failed" && !j.Repair && j.Dir != q.dir
		}
	}
	return job{}, false
}
func (q *queue) checkCache(ctx context.Context, key int) dict {
	j, moved := q.cacheJob(key)
	stale := dict{"Error": "任务已变化，请重新检查"}
	if j.Token == "" {
		return stale
	}
	dir := j.cache()
	if st, e := os.Lstat(j.Dir); e != nil || !st.IsDir() {
		return dict{"Error": "原下载目录不可用，请确认磁盘已连接"}
	}
	if st, e := os.Lstat(dir); !os.IsNotExist(e) && (e != nil || !st.IsDir()) {
		return dict{"Error": "无法安全读取缓存目录"}
	}
	var rows []*cacheTrack
	for _, name := range []string{"video", "audio"} {
		path := filepath.Join(dir, name+".mp4")
		if t := inspectTrack(ctx, path, name); t != nil {
			rows = append(rows, t)
		}
		if ctx.Err() != nil {
			return dict{"Error": "检查已停止"}
		}
	}
	cur, changed := q.cacheJob(key)
	if cur.Token != j.Token || cur.State != j.State || changed != moved {
		return stale
	}
	return dict{"Tracks": rows, "Moved": moved}
}
