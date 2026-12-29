package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
)

// Read a bounded chunk at a time. Reject replacements, symlinks and files
// modified while being read. No queue lock is held during a full read.
func digestFile(ctx context.Context, path string) (string, error) {
	before, err := os.Lstat(path)
	if err != nil || !before.Mode().IsRegular() {
		return "", errors.New("文件不存在或不是普通文件")
	}
	f, err := os.Open(path)
	if err != nil {
		return "", errors.New("文件无法读取")
	}
	defer f.Close()
	stable := func(st os.FileInfo, e error) bool {
		return e == nil && os.SameFile(before, st) && before.Size() == st.Size() && before.ModTime().Equal(st.ModTime())
	}
	changed := errors.New("读取期间文件发生变化")
	if !stable(f.Stat()) {
		return "", changed
	}
	hash := sha256.New()
	buf := make([]byte, min(before.Size(), 256*1024-1)+1)
	var count int64
	for {
		if ctx.Err() != nil {
			return "", ctx.Err()
		}
		n, e := f.Read(buf)
		if n > 0 {
			hash.Write(buf[:n])
			count += int64(n)
		}
		if e == io.EOF {
			break
		}
		if e != nil {
			return "", errors.New("读取失败，请检查权限和磁盘连接")
		}
		if count > before.Size() {
			return "", changed
		}
	}
	if count != before.Size() || !stable(f.Stat()) || !stable(os.Lstat(path)) {
		return "", changed
	}
	return hex.EncodeToString(hash.Sum(nil)), nil
}

func checksumOK(s string) bool {
	if len(s) != sha256.Size*2 {
		return false
	}
	_, e := hex.DecodeString(s)
	return e == nil
}

func validateHistory(ctx context.Context, h record, deep bool) fileCheck {
	c, sizes := inspectPaths(h)
	if c.State == "blocked" {
		return c
	}
	paths := recordedFiles(h)
	if len(h.Hashes) > 0 && len(h.Hashes) != len(paths) || len(h.Sizes) > 0 && len(h.Sizes) != len(paths) {
		c.State = "blocked"
		c.Problems = append(c.Problems, "历史记录中的文件数量不一致")
		return c
	}
	for i, p := range paths {
		if ctx.Err() != nil {
			return fileCheck{State: "blocked", Problems: []string{"检查已停止"}}
		}
		if sizes[i] == 0 {
			continue
		}
		if len(h.Sizes) > 0 && sizes[i] != h.Sizes[i] {
			c.State = "changed"
			c.Problems = append(c.Problems, "大小不符 · "+filepath.Base(p))
			continue
		}
		if !deep || len(h.Hashes) == 0 {
			continue
		}
		if !checksumOK(h.Hashes[i]) {
			c.State = "blocked"
			c.Problems = append(c.Problems, "校验记录异常，请核对历史记录")
			return c
		}
		sum, e := digestFile(ctx, p)
		if e != nil {
			c.State = "blocked"
			c.Problems = append(c.Problems, filepath.Base(p)+" · "+e.Error())
			return c
		}
		if sum != h.Hashes[i] {
			c.State = "changed"
			c.Problems = append(c.Problems, "内容不符 · "+filepath.Base(p))
		} else {
			c.Verified++
		}
	}
	if deep && c.State == "ready" {
		if c.Verified == c.Total {
			c.State = "verified"
		} else {
			c.State = "unverified"
		}
	}
	return c
}

// Only allow explicit enrollment for complete, previously untracked files.
// This establishes a reference for future changes, not proof of origin.
func (q *queue) enrollHistory(ctx context.Context, h record) dict {
	if len(h.Hashes) > 0 {
		return dict{"Error": "已有校验记录，不能覆盖"}
	}
	c := validateHistory(ctx, h, false)
	if c.State != "ready" || h.Bytes <= 0 || c.Bytes != h.Bytes {
		return dict{"Error": "文件缺失或大小与历史不符，未建立校验记录"}
	}
	var sizes []int64
	var sums []string
	for _, p := range recordedFiles(h) {
		st, e := os.Lstat(p)
		if e != nil {
			return dict{"Error": "读取文件失败"}
		}
		sum, e := digestFile(ctx, p)
		if e != nil {
			return dict{"Error": "建立校验记录失败，请检查文件后重试"}
		}
		sums = append(sums, sum)
		sizes = append(sizes, st.Size())
	}
	q.mu.Lock()
	defer q.mu.Unlock()
	if ctx.Err() != nil || q.db == "" {
		return dict{"Error": "操作已停止或历史不可写"}
	}
	for i, cur := range q.history {
		if cur.Ref != h.Ref {
			continue
		}
		if len(cur.Hashes) > 0 || cur.File != h.File {
			break
		}
		for _, j := range q.jobs {
			if (j.Link == h.Link || j.ID == h.ID) && (active(j.State) || j.State == "paused" || j.Repair) {
				return dict{"Error": "该作品仍有待处理任务，请稍后再试"}
			}
		}
		copyRows := append([]record(nil), q.history...)
		cur.Ref = token()
		cur.Hashes = sums
		cur.Sizes = sizes
		copyRows[i] = cur
		data, err := json.Marshal(diskState{q.jobs, copyRows, q.next, q.cfg})
		if err != nil || atomicFile(q.db, data) != nil {
			return dict{"Error": "保存失败，原历史已保留"}
		}
		q.history = copyRows
		return dict{"Record": cur}
	}
	return dict{"Error": "历史已改变，请刷新后再试"}
}

// The queue keeps the original paths until publication succeeds. A changed
// file must not be used as input or replaced in place during a repair.
func repairInputs(ctx context.Context, j *job) (recipe, retained, error) {
	if !j.Repair {
		return j.Recipe, retained{}, nil
	}
	if len(j.Hashes) > 0 && len(j.Hashes) != len(j.Files) || len(j.RepairSizes) > 0 && len(j.RepairSizes) != len(j.Files) {
		return recipe{}, retained{}, errors.New("文件清单异常，请重新检查历史")
	}
	ignored := make(map[string]bool)
	for i, path := range j.Files {
		rel, e := filepath.Rel(j.Dir, path)
		if e != nil || !filepath.IsLocal(rel) {
			ignored[path] = true
			continue
		}
		st, e := os.Lstat(path)
		if e != nil || !st.Mode().IsRegular() || st.Size() == 0 {
			ignored[path] = true
			continue
		}
		if len(j.RepairSizes) > 0 && st.Size() != j.RepairSizes[i] {
			ignored[path] = true
			continue
		}
		if len(j.Hashes) > 0 {
			if !checksumOK(j.Hashes[i]) {
				return recipe{}, retained{}, errors.New("校验记录异常，已停止补齐")
			}
			sum, e := digestFile(ctx, path)
			if e != nil {
				return recipe{}, retained{}, e
			}
			if sum != j.Hashes[i] {
				ignored[path] = true
			}
		}
	}
	r, old := remainingExcept(j, ignored)
	return r, old, nil
}
