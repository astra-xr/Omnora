package main

import (
	"context"
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"time"
)

// Only the native picker supplies the root. The web UI returns opaque
// references, never paths. A preview is immutable and can be used only once.
type location struct {
	Ref, Title, From, To, Reason string
	Count                        int
	PerFile, Content             bool
	paths                        []string
	files                        []os.FileInfo
}
type movePlan struct {
	ID, Root string
	Rows     []*location
	created  time.Time
}

func originalMissing(h record) string {
	if h.Bytes <= 0 || !filepath.IsAbs(h.File) {
		return "缺少原始大小或路径"
	}
	seen := map[string]bool{}
	for _, p := range recordedFiles(h) {
		if !filepath.IsAbs(p) || filepath.Clean(p) != p || filepath.Dir(p) != filepath.Dir(h.File) || seen[p] {
			return "原路径记录异常"
		}
		seen[p] = true
		if _, err := os.Lstat(p); err == nil {
			return "原位置仍有文件，未修改"
		} else if !errors.Is(err, os.ErrNotExist) {
			return "无法核对原位置"
		}
	}
	return ""
}

func matchGroup(ctx context.Context, h record, dir string) ([]string, []os.FileInfo) {
	var total int64
	var files []os.FileInfo
	paths := recordedFiles(h)
	if len(h.Sizes) > 0 && len(h.Sizes) != len(paths) {
		return nil, nil
	}
	for i, p := range paths {
		f := filepath.Join(dir, filepath.Base(p))
		st, err := os.Lstat(f)
		if err != nil || !st.Mode().IsRegular() || st.Size() <= 0 || st.Size() > h.Bytes-total {
			return nil, nil
		}
		if len(h.Sizes) > 0 && h.Sizes[i] != st.Size() {
			return nil, nil
		}
		total += st.Size()
		paths[i] = f
		files = append(files, st)
	}
	if total != h.Bytes {
		return nil, nil
	}
	if len(h.Hashes) > 0 {
		if len(h.Hashes) != len(paths) {
			return nil, nil
		}
		for i, f := range paths {
			sum, e := digestFile(ctx, f)
			if e != nil || sum != h.Hashes[i] {
				return nil, nil
			}
		}
	}
	return paths, files
}

func scanLocations(ctx context.Context, root string, targets []record) (*movePlan, error) {
	if !filepath.IsAbs(root) {
		return nil, errors.New("请选择完整目录")
	}
	root, err := filepath.EvalSymlinks(root)
	if err != nil {
		return nil, errors.New("无法访问所选文件夹")
	}
	if st, e := os.Stat(root); e != nil || !st.IsDir() {
		return nil, errors.New("请选择可访问的文件夹")
	}
	plan := &movePlan{ID: token(), Root: root}
	byName := map[string][]int{}
	for i, h := range targets {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		row := &location{Ref: h.Ref, Title: h.Title, From: h.File, Count: len(recordedFiles(h)), PerFile: len(h.Sizes) > 0, Content: len(h.Hashes) > 0, Reason: originalMissing(h)}
		plan.Rows = append(plan.Rows, row)
		if row.Reason == "" {
			name := filepath.Base(h.File)
			byName[name] = append(byName[name], i)
			row.Reason = "没有找到文件名和大小都匹配的整组文件"
			if row.Content {
				row.Reason = "没有找到文件齐全且 SHA-256 一致的整组文件"
			}
		}
	}
	entries := 0
	if len(byName) > 0 {
		err = filepath.WalkDir(root, func(path string, d fs.DirEntry, err error) error {
			if ctx.Err() != nil {
				return ctx.Err()
			}
			if err != nil {
				return errors.New("部分目录无法读取，请选择更具体的文件夹")
			}
			entries++
			if entries > 100000 {
				return errors.New("超过 10 万个目录项，请缩小查找范围")
			}
			if d.Type()&os.ModeSymlink != 0 {
				return nil
			}
			if d.IsDir() {
				if path != root && strings.HasPrefix(d.Name(), ".shiguang-") {
					return filepath.SkipDir
				}
				return nil
			}
			for _, i := range byName[d.Name()] {
				row := plan.Rows[i]
				if row.Count == 0 {
					continue
				}
				paths, files := matchGroup(ctx, targets[i], filepath.Dir(path))
				if len(paths) == 0 {
					continue
				}
				if row.To != "" {
					row.Reason = "多个目录符合条件，请选择更具体的文件夹"
					row.To = ""
					row.paths = nil
					row.files = nil
					row.Count = 0
					continue
				}
				row.To, row.paths, row.files, row.Reason = paths[0], paths, files, ""
			}
			return nil
		})
		if err != nil {
			return nil, err
		}
	}
	// Never bind two historical records to one file, even for shared sidecars.
	used := map[string]*location{}
	for _, row := range plan.Rows {
		for _, p := range row.paths {
			if prev := used[p]; prev != nil {
				row.Reason = "多条历史指向同一文件"
				prev.Reason = row.Reason
			}
			used[p] = row
		}
	}
	plan.created = time.Now()
	return plan, nil
}

func (s *service) previewLocations(ctx context.Context, refs []string) dict {
	if !s.picking.CompareAndSwap(false, true) {
		return dict{"Error": "请先关闭已打开的文件夹窗口"}
	}
	defer s.picking.Store(false)
	targets, err := s.q.historyTargets(refs)
	if err != nil {
		return dict{"Error": err.Error()}
	}
	if len(targets) != len(refs) {
		return dict{"Error": "历史已变化，请刷新后重试"}
	}
	dir, err := pickFolder("选择移动后的文件夹（包含子目录）")
	if err != nil {
		return dict{"Error": err.Error()}
	}
	if dir == "" {
		return dict{"Cancelled": true}
	}
	plan, err := scanLocations(ctx, dir, targets)
	if err != nil {
		return dict{"Error": err.Error()}
	}
	if ctx.Err() != nil {
		return dict{"Cancelled": true}
	}
	s.locations.Store(plan)
	return dict{"Plan": plan}
}

func unchangedLocation(ctx context.Context, root string, row *location, h record) bool {
	if row.Reason != "" || row.From != h.File || originalMissing(h) != "" {
		return false
	}
	dir := filepath.Dir(row.To)
	real, err := filepath.EvalSymlinks(dir)
	if err != nil || real != dir {
		return false
	}
	rel, err := filepath.Rel(root, real)
	if err != nil || !filepath.IsLocal(rel) {
		return false
	}
	paths, files := matchGroup(ctx, h, dir)
	if len(files) == 0 || len(files) != len(row.files) {
		return false
	}
	for i, f := range files {
		old := row.files[i]
		if paths[i] != row.paths[i] || !os.SameFile(old, f) || old.Size() != f.Size() || !old.ModTime().Equal(f.ModTime()) {
			return false
		}
	}
	return true
}

func (s *service) applyLocations(ctx context.Context, id string, refs []string) dict {
	plan := s.locations.Load()
	if plan == nil || plan.ID != id || time.Since(plan.created) > 10*time.Minute {
		return dict{"Error": "预览已失效，请重新定位"}
	}
	targets, err := s.q.historyTargets(refs)
	if err != nil {
		return dict{"Error": err.Error()}
	}
	if len(targets) != len(refs) {
		return dict{"Error": "历史已更新，请重新定位"}
	}
	rows := map[string]*location{}
	for _, r := range plan.Rows {
		if r.Reason == "" {
			rows[r.Ref] = r
		}
	}
	selected := map[string]*location{}
	for _, h := range targets {
		row := rows[h.Ref]
		if row == nil || !unchangedLocation(ctx, plan.Root, row, h) {
			return dict{"Error": "文件已变化或不在候选清单中，本次未更新，请重新定位"}
		}
		selected[h.Ref] = row
	}
	if ctx.Err() != nil || !s.locations.CompareAndSwap(plan, nil) {
		return dict{"Error": "预览已失效，请重新定位"}
	}
	if err = s.q.commitLocations(selected); err != nil {
		return dict{"Error": err.Error()}
	}
	return dict{"Updated": len(selected)}
}

// Persist a staged copy before changing any in-memory queue or history pointer.
func (q *queue) commitLocations(selected map[string]*location) error {
	q.mu.Lock()
	defer q.mu.Unlock()
	if q.db == "" {
		return errors.New("历史存储不可用，无法更新")
	}
	history := append([]record(nil), q.history...)
	jobs := append([]*job(nil), q.jobs...)
	owned := map[string]bool{}
	for _, h := range history {
		for _, p := range recordedFiles(h) {
			owned[p] = true
		}
	}
	count := 0
	for i, h := range history {
		row := selected[h.Ref]
		if row == nil {
			continue
		}
		if row.From != h.File {
			return errors.New("历史路径已变化，请重新定位")
		}
		for _, p := range row.paths {
			if owned[p] {
				return errors.New("目标文件已关联其他记录，本次未更新")
			}
			owned[p] = true
		}
		for k, j := range jobs {
			if j.ID != h.ID && j.Link != h.Link {
				continue
			}
			if active(j.State) || j.State == "paused" || j.Repair {
				return errors.New("相关作品仍在队列处理中，请结束任务后再定位")
			}
			if filepath.Join(j.Dir, j.File) != h.File {
				continue
			}
			if j.State != "done" && j.State != "partial" {
				return errors.New("关联任务未完成，请先处理队列异常")
			}
			clone := *j
			clone.Dir = filepath.Dir(row.To)
			clone.File = filepath.Base(row.To)
			clone.Files = append([]string(nil), row.paths...)
			clone.Token = token()
			jobs[k] = &clone
		}
		h.Ref = token()
		h.File = row.To
		h.Files = append([]string(nil), row.paths...)
		h.Sizes = nil
		for _, st := range row.files {
			h.Sizes = append(h.Sizes, st.Size())
		}
		history[i] = h
		count++
	}
	if count == 0 || count != len(selected) {
		return errors.New("历史已变化，未更新路径")
	}
	raw, err := json.Marshal(diskState{jobs, history, q.next, q.cfg})
	if err != nil || atomicFile(q.db, raw) != nil {
		return errors.New("无法保存新路径，原记录已保留，请检查磁盘空间或权限")
	}
	q.jobs, q.history, q.warning = jobs, history, ""
	return nil
}
